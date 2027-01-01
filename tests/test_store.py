import gzip
import hashlib
import json
import os

import pytest

import biodbcore
from biodbcore.download import lock_for
from biodbcore.errors import FetchError
from biodbcore.http import Client
from biodbcore.model import Item, Kind, RemoteFile
from biodbcore.store import fetch_file, read_record, record_path

BODY = os.urandom(50_000)
MD5 = hashlib.md5(BODY).hexdigest()


def setup(server, md5=MD5):
    url = server.add("/v.vcf.gz", BODY)
    remote = RemoteFile(url=url, name="v.vcf.gz", bytes=len(BODY), md5=md5, format="vcf.gz")
    item = Item("ena-variants", "ERZ1", Kind.VARIANTS, "t", (remote,))
    return Client(rates={"127.0.0.1": 1000.0}), item, remote


def test_record_fields_after_fetch(server, tmp_path):
    client, item, remote = setup(server)
    final = tmp_path / "v.vcf.gz"
    outcome = fetch_file(client, item, remote, final, query={"item": item.id})
    assert outcome.status == "downloaded"
    record = json.loads(record_path(final).read_text())
    assert record_path(final).name == "v.vcf.gz.biodbcore.json"
    assert record["item"] == "ena-variants:ERZ1"
    assert record["source"] == "ena-variants"
    assert record["accession"] == "ERZ1"
    assert record["url"] == remote.url
    assert record["bytes"] == len(BODY)
    assert record["md5_expected"] == record["md5_actual"] == MD5
    assert record["check"] == "md5"
    assert record["checksum"] == "md5 from source"
    assert record["fetched_at"].endswith("Z")
    assert record["biodbcore_version"] == biodbcore.__version__
    assert record["query"] == {"item": "ena-variants:ERZ1"}
    assert not list(tmp_path.glob("*.tmp"))


def test_second_fetch_sends_no_data_request(server, tmp_path):
    client, item, remote = setup(server)
    final = tmp_path / "v.vcf.gz"
    fetch_file(client, item, remote, final)
    outcome = fetch_file(client, item, remote, final)
    assert outcome.status == "present"
    assert len(server.data_requests("/v.vcf.gz")) == 1


def test_final_file_without_record_and_wrong_md5_is_downloaded_again(server, tmp_path):
    client, item, remote = setup(server)
    final = tmp_path / "v.vcf.gz"
    final.write_bytes(b"x" * len(BODY))
    outcome = fetch_file(client, item, remote, final)
    assert outcome.status == "downloaded"
    assert final.read_bytes() == BODY
    assert len(server.data_requests("/v.vcf.gz")) == 1


def test_final_file_without_record_and_right_md5_gets_a_record(server, tmp_path):
    client, item, remote = setup(server)
    final = tmp_path / "v.vcf.gz"
    final.write_bytes(BODY)
    outcome = fetch_file(client, item, remote, final)
    assert outcome.status == "checked"
    assert read_record(final)["check"] == "md5"
    assert server.data_requests("/v.vcf.gz") == []


def test_record_of_other_size_is_not_trusted(server, tmp_path):
    client, item, remote = setup(server)
    final = tmp_path / "v.vcf.gz"
    fetch_file(client, item, remote, final)
    final.write_bytes(BODY[:-1])
    outcome = fetch_file(client, item, remote, final)
    assert outcome.status == "downloaded"
    assert final.read_bytes() == BODY


def test_old_file_stays_when_its_replacement_fails(server, tmp_path):
    client, item, remote = setup(server)
    final = tmp_path / "v.vcf.gz"
    final.write_bytes(b"old version")
    server.routes["/v.vcf.gz"].status = 404
    with pytest.raises(FetchError):
        fetch_file(client, item, remote, final)
    assert final.read_bytes() == b"old version"


def test_record_with_another_md5_is_not_trusted(server, tmp_path):
    client, item, remote = setup(server)
    final = tmp_path / "v.vcf.gz"
    fetch_file(client, item, remote, final)
    final.write_bytes(os.urandom(len(BODY)))
    record = read_record(final)
    record["md5_actual"] = record["md5_expected"] = "0" * 32
    record_path(final).write_text(json.dumps(record))
    assert fetch_file(client, item, remote, final).status == "downloaded"
    assert final.read_bytes() == BODY


@pytest.mark.parametrize("text", ["[]", "{url}"])
def test_record_that_is_not_complete_is_ignored(server, tmp_path, text):
    client, item, remote = setup(server)
    final = tmp_path / "v.vcf.gz"
    final.write_bytes(BODY)
    incomplete = json.dumps({"url": remote.url, "bytes": len(BODY)})
    record_path(final).write_text(text.replace("{url}", incomplete))
    outcome = fetch_file(client, item, remote, final)
    assert (outcome.status, outcome.record["check"]) == ("checked", "md5")


def test_existing_gzip_without_md5_must_be_valid_gzip(server, tmp_path):
    client, item, remote = setup(server, md5=None)
    final = tmp_path / "v.vcf.gz"
    final.write_bytes(os.urandom(len(BODY)))
    server.routes["/v.vcf.gz"].body = gzip.compress(b"x") + b"\0" * (len(BODY) - len(gzip.compress(b"x")))
    assert fetch_file(client, item, remote, final).status == "downloaded"


def test_existing_file_is_not_touched_while_another_process_holds_the_lock(server, tmp_path):
    client, item, remote = setup(server)
    final = tmp_path / "v.vcf.gz"
    final.write_bytes(b"stale")
    lock = lock_for(final)
    lock.acquire()
    try:
        with pytest.raises(FetchError, match="already downloading in another process"):
            fetch_file(client, item, remote, final)
    finally:
        lock.release()
    assert final.read_bytes() == b"stale"
    assert not record_path(final).exists()


def test_existing_gzip_is_downloaded_again_when_the_source_gives_no_size_or_md5(server, tmp_path):
    url = server.add("/v.vcf.gz", gzip.compress(b"new"))
    remote = RemoteFile(url=url, name="v.vcf.gz", bytes=None, md5=None, format="vcf.gz")
    item = Item("ena-variants", "ERZ1", Kind.VARIANTS, "t", (remote,))
    final = tmp_path / "v.vcf.gz"
    final.write_bytes(gzip.compress(b"old"))
    assert fetch_file(Client(rates={"127.0.0.1": 1000.0}), item, remote, final).status == "downloaded"
    assert gzip.decompress(final.read_bytes()) == b"new"


def damage(final):
    data = bytearray(final.read_bytes())
    data[100:104] = bytes(b ^ 0xFF for b in data[100:104])
    final.write_bytes(bytes(data))


@pytest.mark.parametrize("with_source_md5", [True, False])
def test_damaged_present_file_is_downloaded_again(server, tmp_path, caplog, with_source_md5):
    body = gzip.compress(os.urandom(50_000))
    digest = hashlib.md5(body).hexdigest()
    url = server.add("/v.vcf.gz", body)
    remote = RemoteFile(url=url, name="v.vcf.gz", bytes=len(body), md5=digest if with_source_md5 else None, format="vcf.gz")
    item = Item("ena-variants", "ERZ1", Kind.VARIANTS, "t", (remote,))
    client = Client(rates={"127.0.0.1": 1000.0})
    final = tmp_path / "v.vcf.gz"
    fetch_file(client, item, remote, final)
    damage(final)
    with caplog.at_level("INFO", logger="biodbcore"):
        outcome = fetch_file(client, item, remote, final)
    assert (outcome.status, final.read_bytes()) == ("downloaded", body)
    assert len(server.data_requests("/v.vcf.gz")) == 2
    assert f"v.vcf.gz changed on disk: its MD5 is not {digest}. Downloading it again." in caplog.text


def test_record_says_when_the_source_gives_no_checksum(server, tmp_path):
    body = gzip.compress(b">P1\nMSIP\n")
    url = server.add("/p.fasta.gz", body)
    remote = RemoteFile(url=url, name="p.fasta.gz", bytes=None, md5=None, format="fasta.gz")
    item = Item("uniprot", "P1", Kind.PROTEIN, "t", (remote,))
    final = tmp_path / "p.fasta.gz"
    fetch_file(Client(rates={"127.0.0.1": 1000.0}), item, remote, final)
    record = read_record(final)
    assert (record["checksum"], record["check"], record["md5_expected"]) == ("none from source", "gzip", None)
    assert record["md5_actual"] == hashlib.md5(body).hexdigest()


def test_damaged_file_without_source_size_or_checksum_is_downloaded_again(server, tmp_path):
    body = gzip.compress(os.urandom(50_000))
    url = server.add("/m.cif.gz", body)
    remote = RemoteFile(url=url, name="m.cif.gz", bytes=None, md5=None, format="cif.gz")
    item = Item("alphafold", "AF-P1-F1", Kind.STRUCTURE, "t", (remote,))
    client = Client(rates={"127.0.0.1": 1000.0})
    final = tmp_path / "m.cif.gz"
    fetch_file(client, item, remote, final)
    assert fetch_file(client, item, remote, final).status == "present"
    damage(final)
    outcome = fetch_file(client, item, remote, final)
    assert (outcome.status, final.read_bytes()) == ("downloaded", body)
    assert len(server.data_requests("/m.cif.gz")) == 2


def test_record_without_a_digest_and_no_source_md5_proves_nothing(server, tmp_path):
    body = gzip.compress(b"new")
    remote = RemoteFile(url=server.add("/v.vcf.gz", body), name="v.vcf.gz", bytes=len(body), md5=None, format="vcf.gz")
    final = tmp_path / "v.vcf.gz"
    final.write_bytes(os.urandom(len(body)))
    record_path(final).write_text(json.dumps({"url": remote.url, "bytes": len(body), "check": "gzip"}))
    item = Item("ena-variants", "ERZ1", Kind.VARIANTS, "t", (remote,))
    outcome = fetch_file(Client(rates={"127.0.0.1": 1000.0}), item, remote, final)
    assert (outcome.status, final.read_bytes()) == ("downloaded", body)


def test_new_address_without_source_md5_downloads_again_when_the_size_is_equal(server, tmp_path):
    client = Client(rates={"127.0.0.1": 1000.0})
    first = RemoteFile(url=server.add("/a.vcf", b"abcdef"), name="v.vcf", bytes=6, md5=None, format="vcf")
    second = RemoteFile(url=server.add("/b.vcf", b"ghijkl"), name="v.vcf", bytes=6, md5=None, format="vcf")
    final = tmp_path / "v.vcf"
    fetch_file(client, Item("ena-variants", "ERZ1", Kind.VARIANTS, "t", (first,)), first, final)
    outcome = fetch_file(client, Item("ena-variants", "ERZ1", Kind.VARIANTS, "t", (second,)), second, final)
    assert (outcome.status, final.read_bytes()) == ("downloaded", b"ghijkl")
    assert len(server.data_requests("/b.vcf")) == 1
