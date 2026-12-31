import gzip
import hashlib
import os
import signal
import subprocess
import sys
import textwrap
import time

import pytest

from biodbcore.download import download
from biodbcore.download import part_path
from biodbcore.errors import FetchError, SizeLimitError
from biodbcore.http import Client
from biodbcore.model import RemoteFile

BODY = os.urandom(200_000)
MD5 = hashlib.md5(BODY).hexdigest()
SOME_MD5 = "0" * 32


def client():
    return Client(rates={"127.0.0.1": 1000.0}, sleep=lambda seconds: None)


def remote(url, name="data.bin", size=len(BODY), md5=MD5, fmt="bin"):
    return RemoteFile(url=url, name=name, bytes=size, md5=md5, format=fmt)


def test_download_checks_md5_and_renames(server, tmp_path):
    url = server.add("/f", BODY)
    final = tmp_path / "data.bin"
    result = download(client(), remote(url), final)
    assert final.read_bytes() == BODY
    assert not (tmp_path / "data.bin.part").exists()
    assert result.md5_actual == MD5
    assert result.check == "md5"
    assert result.bytes == len(BODY)


def test_wrong_md5_deletes_part_and_fails(server, tmp_path):
    url = server.add("/f", BODY)
    final = tmp_path / "data.bin"
    wrong = "0" * 32
    with pytest.raises(FetchError) as error:
        download(client(), remote(url, md5=wrong), final)
    assert str(error.value) == (
        f"Checksum mismatch for data.bin: expected {wrong}, got {MD5}. The partial file is deleted."
    )
    assert not final.exists()
    assert not (tmp_path / "data.bin.part").exists()


def test_wrong_size_deletes_part_and_fails(server, tmp_path):
    url = server.add("/f", BODY)
    with pytest.raises(FetchError, match="Size mismatch"):
        download(client(), remote(url, md5=None, size=len(BODY) + 1), tmp_path / "data.bin")
    assert not (tmp_path / "data.bin.part").exists()
    assert not (tmp_path / "data.bin").exists()


def test_resume_from_part_file(server, tmp_path):
    url = server.add("/f", BODY)
    part = tmp_path / "data.bin.part"
    part.write_bytes(BODY[:50_000])
    download(client(), remote(url), tmp_path / "data.bin")
    assert server.requests[-1]["headers"]["Range"] == "bytes=50000-"
    assert (tmp_path / "data.bin").read_bytes() == BODY


def test_restart_when_source_ignores_range(server, tmp_path):
    url = server.add("/f", BODY, ranges=False)
    part = tmp_path / "data.bin.part"
    part.write_bytes(b"x" * 50_000)
    result = download(client(), remote(url), tmp_path / "data.bin")
    assert server.requests[-1]["headers"]["Range"] == "bytes=50000-"
    assert result.md5_actual == MD5


def test_resume_after_sigkill(server, tmp_path):
    url = server.add("/f", BODY, chunk_size=4096, chunk_delay=0.05)
    final = tmp_path / "data.bin"
    part = tmp_path / "data.bin.part"
    child = subprocess.Popen([sys.executable, "-c", _fetch_script(url, final)])
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and (not part.exists() or part.stat().st_size < 40_000):
        time.sleep(0.02)
    os.kill(child.pid, signal.SIGKILL)
    child.wait()
    received = part.stat().st_size
    assert 0 < received < len(BODY)
    assert not final.exists()

    server.routes["/f"].chunk_size = 0
    result = download(client(), remote(url), final)
    assert server.requests[-1]["headers"]["Range"] == f"bytes={received}-"
    assert result.md5_actual == MD5
    assert final.read_bytes() == BODY


def test_second_parallel_download_fails_at_once(server, tmp_path):
    url = server.add("/f", BODY, chunk_size=4096, chunk_delay=0.02)
    final = tmp_path / "data.bin"
    part = tmp_path / "data.bin.part"
    child = subprocess.Popen([sys.executable, "-c", _fetch_script(url, final)])
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not part.exists():
            time.sleep(0.02)
        started = time.monotonic()
        with pytest.raises(FetchError, match="already downloading"):
            download(client(), remote(url), final)
        assert time.monotonic() - started < 2
    finally:
        child.kill()
        child.wait()


def test_unknown_size_stops_at_limit(server, tmp_path):
    url = server.add("/f", BODY)
    with pytest.raises(FetchError, match="size limit"):
        download(client(), remote(url, size=None, md5=None), tmp_path / "data.bin", max_bytes=100_000)
    assert not (tmp_path / "data.bin.part").exists()
    assert not (tmp_path / "data.bin").exists()


def test_gzip_test_without_md5(server, tmp_path):
    good = gzip.compress(b"ACGT\n" * 1000)
    url = server.add("/g.gz", good)
    result = download(client(), remote(url, name="g.gz", size=None, md5=None, fmt="gz"), tmp_path / "g.gz")
    assert result.check == "gzip"


def test_broken_gzip_without_md5_fails(server, tmp_path):
    bad = gzip.compress(b"ACGT\n" * 1000)[:-20]
    url = server.add("/g.gz", bad)
    with pytest.raises(FetchError, match="gzip"):
        download(client(), remote(url, name="g.gz", size=None, md5=None, fmt="gz"), tmp_path / "g.gz")
    assert not (tmp_path / "g.gz").exists()
    assert not (tmp_path / "g.gz.part").exists()


def test_size_only_check(server, tmp_path):
    url = server.add("/f", BODY)
    assert download(client(), remote(url, md5=None), tmp_path / "data.bin").check == "size"


def test_http_error_fails_with_status(server, tmp_path):
    url = server.add("/f", BODY, status=404)
    with pytest.raises(FetchError, match="404"):
        download(client(), remote(url), tmp_path / "data.bin")


def _fetch_script(url, final):
    return textwrap.dedent(
        f"""
        from pathlib import Path
        from biodbcore.download import download
        from biodbcore.http import Client
        from biodbcore.model import RemoteFile
        download(
            Client(rates={{"127.0.0.1": 1000.0}}),
            RemoteFile(url={url!r}, name="data.bin", bytes={len(BODY)}, md5={MD5!r}, format="bin"),
            Path({str(final)!r}),
        )
        """
    )


def test_dropped_connection_resumes_from_the_part_file(server, tmp_path):
    url = server.add("/f", BODY, drops=2, drop_after=70_000)
    result = download(client(), remote(url), tmp_path / "data.bin")
    assert (result.check, result.path.read_bytes()) == ("md5", BODY)
    gets = server.data_requests("/f")
    assert [r["headers"].get("Range") for r in gets] == [None, "bytes=70000-", "bytes=140000-"]


def test_connection_that_keeps_dropping_fails_and_keeps_the_part_file(server, tmp_path):
    body = os.urandom(600_000)
    url = server.add("/f", body, drops=4, drop_after=70_000)
    final = tmp_path / "data.bin"
    file = remote(url, size=len(body), md5=hashlib.md5(body).hexdigest())
    with pytest.raises(FetchError) as error:
        download(client(), file, final)
    assert str(error.value) == (
        "The download of data.bin stopped at 280 kB of 600 kB after 4 tries (ChunkedEncodingError). "
        "Run fetch again to continue."
    )
    assert (final.with_name("data.bin.part").stat().st_size, final.exists()) == (4 * 70_000, False)
    assert download(client(), file, final).path.read_bytes() == body


def test_stale_part_longer_than_the_file_starts_again(server, tmp_path):
    url = server.add("/f", BODY)
    final = tmp_path / "data.bin"
    final.with_name("data.bin.part").write_bytes(BODY + b"older and longer")
    result = download(client(), remote(url, size=None, md5=None), final)
    assert (result.check, final.read_bytes()) == ("none", BODY)


def test_reply_for_another_range_starts_again(server, tmp_path):
    def reply(query, headers):
        if headers.get("Range"):
            return 206, BODY[100:], {"Content-Range": f"bytes 100-{len(BODY) - 1}/{len(BODY)}"}
        return 200, BODY

    url = server.add("/f", handler=reply)
    final = tmp_path / "data.bin"
    final.with_name("data.bin.part").write_bytes(BODY[:5000])
    assert download(client(), remote(url), final).path.read_bytes() == BODY
    assert [r["headers"].get("Range") for r in server.data_requests("/f")] == ["bytes=5000-", None]


def test_download_stops_when_the_file_passes_its_declared_size(server, tmp_path):
    url = server.add("/f", BODY)
    final = tmp_path / "data.bin"
    with pytest.raises(FetchError, match=r"^Size mismatch for data.bin: expected 1000 bytes, got more. The partial"):
        download(client(), remote(url, size=1000, md5=None), final)
    assert not final.with_name("data.bin.part").exists()


def test_empty_gzip_file_fails_the_check(server, tmp_path):
    url = server.add("/x.gz", b"")
    with pytest.raises(FetchError, match="is not a valid gzip file"):
        download(client(), remote(url, name="x.gz", size=None, md5=None, fmt="gz"), tmp_path / "x.gz")


def test_gzip_encoded_file_is_kept_as_sent_and_starts_again_without_md5(server, tmp_path):
    body = gzip.compress(os.urandom(150_000), compresslevel=0)
    url = server.add("/model.cif", body, headers={"Content-Encoding": "gzip"}, drops=1, drop_after=70_000)
    file = RemoteFile(url=url, name="model.cif.gz", bytes=None, md5=None, format="cif.gz", encoding="gzip")
    result = download(client(), file, tmp_path / "model.cif.gz")
    assert (tmp_path / "model.cif.gz").read_bytes() == body
    assert result.check == "gzip"
    requests = server.data_requests("/model.cif")
    assert [r["headers"].get("Accept-Encoding") for r in requests] == ["gzip", "gzip"]
    assert requests[1]["headers"].get("Range") is None


def test_other_files_ask_for_identity_encoding(server, tmp_path):
    url = server.add("/f", BODY)
    download(client(), remote(url), tmp_path / "data.bin")
    assert server.data_requests("/f")[0]["headers"].get("Accept-Encoding") == "identity"


def test_resume_that_ends_before_the_announced_total_keeps_the_part(server, tmp_path):
    first, second = gzip.compress(b"a" * 10), gzip.compress(b"b" * 10)
    total = len(first) + len(second) + 21
    final = tmp_path / "model.cif.gz"
    part_path(final).write_bytes(first)
    server.add("/short", handler=lambda q: (206, second, {"Content-Range": f"bytes {len(first)}-{total - 1}/{total}"}))
    file = RemoteFile(url=f"{server.url}/short", name="model.cif.gz", bytes=None, md5=SOME_MD5, format="cif.gz")
    with pytest.raises(FetchError) as error:
        download(client(), file, final)
    assert str(error.value) == (
        f"model.cif.gz ended at {len(first) + len(second)} of {total} bytes. The partial file stays, and the next fetch resumes it."
    )
    assert not final.exists() and part_path(final).stat().st_size == len(first) + len(second)


def test_part_above_the_limit_is_refused_before_a_request(server, tmp_path):
    final = tmp_path / "model.cif.gz"
    part_path(final).write_bytes(gzip.compress(b"a" * 10))
    server.add("/big", b"")
    file = RemoteFile(url=f"{server.url}/big", name="model.cif.gz", bytes=None, md5=SOME_MD5, format="cif.gz")
    with pytest.raises(SizeLimitError, match="model.cif.gz passed the size limit of 10 bytes during download"):
        download(client(), file, final, max_bytes=10)
    assert server.requests == [] and not part_path(final).exists()


def test_html_page_is_not_saved_as_the_file(server, tmp_path):
    page = gzip.compress(b"<html>Service unavailable</html>")
    url = server.add("/page", page, headers={"Content-Type": "text/html; charset=utf-8", "Content-Encoding": "gzip"})
    file = RemoteFile(url=url, name="model.cif.gz", bytes=None, md5=None, format="cif.gz", encoding="gzip")
    with pytest.raises(FetchError) as error:
        download(client(), file, tmp_path / "model.cif.gz")
    assert str(error.value) == f"{url} answered with an HTML page, not the file model.cif.gz."
    assert [p.name for p in tmp_path.iterdir()] == ["model.cif.gz.lock"]


def test_resume_after_a_drop_keeps_the_total_of_the_first_answer(server, tmp_path):
    body = gzip.compress(os.urandom(20_000), compresslevel=0)
    answers = [
        (200, body[:5000], {"Content-Length": str(len(body))}),
        (206, body[5000:6000], {"Content-Range": "bytes 5000-5999/*"}),
    ]
    server.add("/f", handler=lambda q, headers: answers.pop(0))
    final = tmp_path / "x.cif.gz"
    file = RemoteFile(url=f"{server.url}/f", name="x.cif.gz", bytes=None, md5=SOME_MD5, format="cif.gz")
    with pytest.raises(FetchError) as error:
        download(client(), file, final)
    assert str(error.value) == (
        f"x.cif.gz ended at 6000 of {len(body)} bytes. The partial file stays, and the next fetch resumes it."
    )


def test_resume_that_announces_another_total_starts_again(server, tmp_path):
    body = gzip.compress(os.urandom(20_000), compresslevel=0)
    answers = [
        (200, body[:5000], {"Content-Length": str(len(body))}),
        (206, body[5000:], {"Content-Range": f"bytes 5000-{len(body) - 1}/{len(body) + 7}"}),
        (200, body),
    ]
    server.add("/f", handler=lambda q, headers: answers.pop(0))
    final = tmp_path / "x.cif.gz"
    file = RemoteFile(url=f"{server.url}/f", name="x.cif.gz", bytes=None, md5=hashlib.md5(body).hexdigest(), format="cif.gz")
    assert download(client(), file, final).path.read_bytes() == body
    assert [r["headers"].get("Range") for r in server.data_requests("/f")] == [None, "bytes=5000-", None]


@pytest.mark.parametrize("content_type", ["Text/HTML; charset=utf-8", "TEXT/html"])
def test_html_page_is_found_in_any_letter_case(server, tmp_path, content_type):
    url = server.add("/page", b"<html>Service unavailable</html>", headers={"Content-Type": content_type})
    file = RemoteFile(url=url, name="x.cif.gz", bytes=None, md5=None, format="cif.gz")
    with pytest.raises(FetchError, match="answered with an HTML page, not the file x.cif.gz"):
        download(client(), file, tmp_path / "x.cif.gz")


@pytest.mark.parametrize("page", [b"<!DOCTYPE html><html>Busy</html>", b"\n  <HTML><body>Busy</body></HTML>"])
def test_gzip_html_page_without_html_type_fails_the_check(server, tmp_path, page):
    url = server.add("/page", gzip.compress(page), headers={"Content-Type": "application/gzip"})
    file = RemoteFile(url=url, name="x.cif.gz", bytes=None, md5=None, format="cif.gz")
    with pytest.raises(FetchError) as error:
        download(client(), file, tmp_path / "x.cif.gz")
    assert str(error.value) == "x.cif.gz is an HTML page, not the file. The partial file is deleted."
    assert not part_path(tmp_path / "x.cif.gz").exists()


def test_complete_part_is_kept_when_the_416_answer_is_an_html_page(server, tmp_path):
    final = tmp_path / "data.bin"
    part_path(final).write_bytes(BODY)
    server.add("/f", handler=lambda q, headers: (416, b"<html>Range not satisfiable</html>", {"Content-Type": "text/html"}))
    result = download(client(), remote(f"{server.url}/f"), final)
    assert (result.check, final.read_bytes()) == ("md5", BODY)


def test_a_404_page_in_html_gives_the_404(server, tmp_path):
    server.add("/gone", handler=lambda q, headers: (404, b"<html>Not found</html>", {"Content-Type": "text/html"}))
    file = RemoteFile(url=f"{server.url}/gone", name="x.cif.gz", bytes=None, md5=None, format="cif.gz")
    with pytest.raises(FetchError) as error:
        download(client(), file, tmp_path / "x.cif.gz")
    assert str(error.value) == f"{server.url}/gone answered HTTP 404."


def test_part_from_an_earlier_call_without_source_md5_is_not_resumed(server, tmp_path):
    old = gzip.compress(b"old")
    new = gzip.compress(b"new") + gzip.compress(b"tail")
    server.add("/f", new, ranges=True)
    final = tmp_path / "x.cif.gz"
    part_path(final).write_bytes(old)
    file = RemoteFile(url=f"{server.url}/f", name="x.cif.gz", bytes=None, md5=None, format="cif.gz")
    assert download(client(), file, final).path.read_bytes() == new
    assert [r["headers"].get("Range") for r in server.data_requests("/f")] == [None]


def test_retry_without_source_md5_starts_again_and_does_not_join_two_answers(server, tmp_path):
    url = server.add("/f", BODY, drops=1, drop_after=70_000, ranges=True)
    result = download(client(), remote(url, md5=None), tmp_path / "data.bin")
    assert (result.check, result.path.read_bytes()) == ("size", BODY)
    assert [r["headers"].get("Range") for r in server.data_requests("/f")] == [None, None]
