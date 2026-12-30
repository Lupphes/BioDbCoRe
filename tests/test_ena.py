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


def test_search_reads_fields_longer_than_the_csv_limit(server):
    long_list = ";".join(f"ftp.sra.ebi.ac.uk/vol1/x/f{n}.vcf.gz" for n in range(6000))
    assert len(long_list) > 131_072
    server.add("/ena/search", f"analysis_accession\tsubmitted_ftp\nERZ1\t{long_list}\n")
    rows = search(Client(rates={"127.0.0.1": 1000.0}), f"{server.url}/ena", "analysis", "q", ["submitted_ftp"])
    assert rows == [{"analysis_accession": "ERZ1", "submitted_ftp": long_list}]


def test_file_name_with_a_hash_is_quoted_in_the_url():
    row = {"u": "ftp.sra.ebi.ac.uk/vol1/ERZ1/a#1.vcf.gz", "b": "10", "m": "aa"}
    [file] = remote_files(row, "u", "b", "m")
    assert (file.url, file.name) == ("https://ftp.sra.ebi.ac.uk/vol1/ERZ1/a%231.vcf.gz", "a#1.vcf.gz")
