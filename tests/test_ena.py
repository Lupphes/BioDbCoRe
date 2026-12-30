import pytest

from biodbcore.errors import SourceError
from biodbcore.http import Client
from biodbcore.sources.ena import remote_files, search


def test_files_sizes_and_checksums_pair_up():
    row = {"u": "ftp.sra.ebi.ac.uk/a_1.fastq.gz;ftp.sra.ebi.ac.uk/a_2.fastq.gz", "b": "10;20", "m": "aa;bb"}
    files = remote_files(row, "u", "b", "m")
    assert [(f.url, f.bytes, f.md5) for f in files] == [
        ("https://ftp.sra.ebi.ac.uk/a_1.fastq.gz", 10, "aa"),
        ("https://ftp.sra.ebi.ac.uk/a_2.fastq.gz", 20, "bb"),
    ]


@pytest.mark.parametrize("sizes,digests", [("10;20", "aa"), ("10", "aa;bb")])
def test_lists_of_unequal_length_are_a_source_error(sizes, digests):
    row = {"u": "ftp.sra.ebi.ac.uk/a_1.fastq.gz;ftp.sra.ebi.ac.uk/a_2.fastq.gz", "b": sizes, "m": digests}
    with pytest.raises(SourceError, match=r"^ENA lists 2 files with \d sizes and \d MD5 values: ftp.sra"):
        remote_files(row, "u", "b", "m")


def test_search_asks_for_every_row(server):
    server.add("/ena/search", "run_accession\nSRR1\n")
    client = Client(rates={"127.0.0.1": 1000.0})
    assert search(client, f"{server.url}/ena", "read_run", "tax_eq(4932)", ["run_accession"]) == [{"run_accession": "SRR1"}]
    assert server.requests[0]["query"]["limit"] == "0"
