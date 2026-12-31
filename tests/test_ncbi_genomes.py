import json

import pytest

from biodbcore.http import Client
from biodbcore.model import Kind, Organism, Query
from biodbcore.sources.ncbi_genomes import NcbiGenomes
from conftest import saved

REAL_LINKS = ("GCF_000146045.2", "GCF_000240185.1", "GCA_019431265.1")


def serve_ncbi(server, taxa):
    for taxon in taxa:
        reference = saved(f"ncbi/reference-{taxon}.json")
        try:
            others = saved(f"ncbi/assemblies-{taxon}.json")
        except FileNotFoundError:
            others = reference
        server.add(
            f"/datasets/genome/taxon/{taxon}/dataset_report",
            handler=lambda q, r=reference, o=others: r if q.get("filters.reference_only") == "true" else o,
        )
        reports = json.loads(reference).get("reports", []) + json.loads(others).get("reports", [])
        for report in reports:
            serve_assembly(server, report)


def serve_assembly(server, report):
    accession = report["accession"]
    server.add(f"/datasets/genome/accession/{accession}/dataset_report", json.dumps({"reports": [report], "total_count": 1}))
    if accession in REAL_LINKS:
        links = saved(f"ncbi/links-{accession}.json", server)
        md5_text = saved(f"ncbi/md5-{accession}.txt")
    else:
        folder = f"{accession}_{report['assembly_info']['assembly_name'].replace(' ', '_')}"
        links = json.dumps(
            {"assembly_links": [{"assembly_link_type": "FTP_LINK", "resource_link": f"{server.url}/ncbi-ftp/x/{folder}/"}]}
        )
        md5_text = f"0123456789abcdef0123456789abcdef  ./{folder}_genomic.fna.gz\n"
    server.add(f"/datasets/genome/accession/{accession}/links", links)
    folder_url = json.loads(links)["assembly_links"][0]["resource_link"]
    folder_path = folder_url[len(server.url) :]
    server.add(f"{folder_path}md5checksums.txt", md5_text)
    name = folder_path.rstrip("/").rsplit("/", 1)[1]
    server.add(f"{folder_path}{name}_genomic.fna.gz", b"x" * 1234)


def find(server, taxon, limit=10):
    source = NcbiGenomes(api=f"{server.url}/datasets")
    client = Client(rates={"127.0.0.1": 1000.0})
    query = Query(kind=Kind.GENOME, organism=Organism(taxon, "test organism"))
    return source.find(query, client, limit)


@pytest.mark.parametrize("taxon", [4932, 559292])
def test_yeast_reference_first(server, taxon):
    serve_ncbi(server, [taxon])
    answer = find(server, taxon)
    item = answer.items[0]
    assert item.id == "ncbi-genomes:GCF_000146045.2"
    assert item.reference is True
    assert item.label == "R64"
    file = item.files[0]
    assert file.name == "GCF_000146045.2_R64_genomic.fna.gz"
    assert file.md5 == "88c38b957b721dfc50e6c4df03b6242e"
    assert file.bytes == 1234
    assert file.url.endswith("/genomes/all/GCF/000/146/045/GCF_000146045.2_R64/GCF_000146045.2_R64_genomic.fna.gz")


def test_klebsiella_reference(server):
    serve_ncbi(server, [573])
    assert find(server, 573).items[0].accession == "GCF_000240185.1"


def test_two_references_lowest_accession_first(server):
    serve_ncbi(server, [562])
    answer = find(server, 562)
    assert [i.accession for i in answer.items] == ["GCF_000005845.2", "GCF_000008865.2"]
    assert all(i.reference for i in answer.items)
    assert answer.total == 2


def test_no_reference_lists_other_assemblies_by_level(server):
    serve_ncbi(server, [4931])
    answer = find(server, 4931, limit=3)
    assert answer.notes == ["No reference genome for test organism (4931). Other assemblies follow."]
    assert [i.accession for i in answer.items] == ["GCA_019431265.1", "GCA_013180065.1", "GCA_013180125.1"]
    assert answer.total == 8
    assert not any(i.reference for i in answer.items)


def test_sizes_are_integers_in_json(server):
    serve_ncbi(server, [4932])
    details = json.loads(json.dumps(find(server, 4932).items[0].to_dict()))["details"]
    assert (details["genome_size"], details["genome_size_ungapped"]) == (12071326, 12071326)
    assert type(details["genome_size"]) is int and type(details["genome_size_ungapped"]) is int


def test_find_by_accession(server):
    serve_ncbi(server, [4932])
    source = NcbiGenomes(api=f"{server.url}/datasets")
    answer = source.find(Query(accession="GCF_000146045.2"), Client(rates={"127.0.0.1": 1000.0}), 10)
    assert [i.id for i in answer.items] == ["ncbi-genomes:GCF_000146045.2"]
    assert answer.items[0].reference
    assert source.accepts("GCA_019431265.1") and not source.accepts("SRR1")


def test_taxon_without_assemblies(server):
    server.add("/datasets/genome/taxon/1343027/dataset_report", "{}")
    answer = find(server, 1343027)
    assert answer.items == [] and answer.total == 0


def test_missing_fasta_by_accession_is_a_source_error(server):
    from biodbcore.errors import SourceError

    serve_ncbi(server, [573])
    folder = "/ncbi-ftp/genomes/all/GCF/000/240/185/GCF_000240185.1_ASM24018v2/"
    server.add(f"{folder}md5checksums.txt", "")
    del server.routes[f"{folder}GCF_000240185.1_ASM24018v2_genomic.fna.gz"]
    source = NcbiGenomes(api=f"{server.url}/datasets")
    with pytest.raises(SourceError, match=r"gives no MD5 for GCF_000240185.1_ASM24018v2_genomic.fna.gz\.$"):
        source.find(Query(accession="GCF_000240185.1"), Client(rates={"127.0.0.1": 1000.0}), 10)


def test_broken_assembly_in_a_list_is_left_out_with_a_note(server):
    serve_ncbi(server, [562])
    first, second = sorted(r["accession"] for r in json.loads(saved("ncbi/reference-562.json"))["reports"])
    server.add(f"/datasets/genome/accession/{first}/links", json.dumps({"assembly_links": []}))
    answer = find(server, 562)
    assert [i.accession for i in answer.items] == [second]
    assert answer.notes == [f"{first} is left out: NCBI Datasets gives no FTP folder for {first}."]
    assert answer.total == 2


def test_total_comes_from_ncbi_beyond_the_first_page(server):
    reports = json.loads(saved("ncbi/assemblies-4931.json"))["reports"]
    for report in reports:
        serve_assembly(server, report)
    page = json.dumps({"reports": reports, "total_count": 2500, "next_page_token": "abc"})
    server.add("/datasets/genome/taxon/4931/dataset_report", handler=lambda q: "{}" if q.get("filters.reference_only") else page)
    answer = find(server, 4931, limit=2)
    assert answer.total == 2500
    assert answer.notes[-1] == "Ranked the first 8 of 2,500 assemblies."


def test_no_usable_assembly_is_a_source_error(server):
    from biodbcore.errors import SourceError

    serve_ncbi(server, [573])
    server.add("/ncbi-ftp/genomes/all/GCF/000/240/185/GCF_000240185.1_ASM24018v2/md5checksums.txt", "")
    with pytest.raises(SourceError) as error:
        find(server, 573)
    assert str(error.value) == (
        "No usable assembly for test organism (573). GCF_000240185.1 is left out: "
        "The NCBI folder of GCF_000240185.1 gives no MD5 for GCF_000240185.1_ASM24018v2_genomic.fna.gz."
    )


def test_unreachable_links_service_stops_the_search(server):
    from biodbcore.errors import SourceError

    serve_ncbi(server, [4931])
    for accession in [r["accession"] for r in json.loads(saved("ncbi/assemblies-4931.json"))["reports"]]:
        server.add(f"/datasets/genome/accession/{accession}/links", b"", status=503)
    source = NcbiGenomes(api=f"{server.url}/datasets")
    client = Client(rates={"127.0.0.1": 1000.0}, sleep=lambda seconds: None)
    with pytest.raises(SourceError, match="answered HTTP 503 after 4 tries"):
        source.find(Query(kind=Kind.GENOME, organism=Organism(4931, "t")), client, 1)
    assert sum("/links" in r["path"] for r in server.requests) == 4


def test_html_instead_of_json_is_a_source_error(server):
    from biodbcore.errors import SourceError

    server.add("/datasets/genome/taxon/4932/dataset_report", "<html>maintenance</html>")
    with pytest.raises(SourceError, match=r"^NCBI Datasets did not answer with JSON for genome/taxon/4932/dataset_report\.$"):
        find(server, 4932)


@pytest.mark.parametrize("folder", ["https://example.org/other/", "{server}/ncbi-ftp/x/other/"])
def test_a_folder_off_the_hosts_or_without_the_accession_is_a_source_error_before_a_request(server, folder):
    from biodbcore.errors import SourceError

    serve_ncbi(server, [4932])
    accession = "GCF_000146045.2"
    folder = folder.replace("{server}", server.url)
    server.add(f"/datasets/genome/accession/{accession}/links", json.dumps({"assembly_links": [{"assembly_link_type": "FTP_LINK", "resource_link": folder}]}))
    server.add("/ncbi-ftp/x/other/md5checksums.txt", "0123456789abcdef0123456789abcdef  ./other_genomic.fna.gz\n")
    server.add("/ncbi-ftp/x/other/other_genomic.fna.gz", b"x" * 10)
    source = NcbiGenomes(api=f"{server.url}/datasets")
    with pytest.raises(SourceError, match=rf"^NCBI Datasets gave the folder .* for {accession}, which is not an NCBI folder of {accession}\.$"):
        source.find(Query(accession=accession), Client(rates={"127.0.0.1": 1000.0}), 10)
    assert [r for r in server.requests if r["path"].startswith("/ncbi-ftp/x/other/")] == []


def test_a_positive_total_without_reports_is_a_source_error(server):
    from biodbcore.errors import SourceError

    server.add("/datasets/genome/taxon/4932/dataset_report", json.dumps({"total_count": 9}))
    with pytest.raises(SourceError, match=r"^NCBI Datasets counts 9 assemblies for genome/taxon/4932/dataset_report but lists none\.$"):
        find(server, 4932)
