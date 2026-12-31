from biodbcore.http import Client
from biodbcore.model import Kind, Organism, Query
from biodbcore.sources.ena_variants import EnaVariants
from conftest import saved


def find(server, text, query, limit=10):
    lines = text.strip().splitlines()
    server.add("/ena/count", handler=lambda q: f"count\n{len(lines) - 1}\n")
    server.add("/ena/search", handler=lambda q: text)
    return EnaVariants(portal=f"{server.url}/ena").find(query, Client(rates={"127.0.0.1": 1000.0}), limit)


def sent(server, path):
    return [r["query"]["query"] for r in server.requests if r["path"] == path]


def test_yeast_vcf_by_taxon(server):
    answer = find(server, saved("ena/variants-4932.tsv"), Query(kind=Kind.VARIANTS, organism=Organism(4932, "S")))
    assert sent(server, "/ena/count") == ['tax_tree(4932) AND analysis_type="SEQUENCE_VARIATION"']
    assert answer.total == 20
    assert len(answer.items) == 10
    assert all(i.details["scientific_name"] == "Saccharomyces cerevisiae" for i in answer.items)
    assert all(i.files[0].format in ("vcf.gz", "vcf", "bcf") for i in answer.items)
    assert [i.accession for i in answer.items] == sorted(i.accession for i in answer.items)


def test_no_vcf_for_e_coli(server):
    answer = find(server, saved("ena/variants-562.tsv"), Query(kind=Kind.VARIANTS, organism=Organism(562, "E")))
    assert answer.items == [] and answer.total == 0
    assert sent(server, "/ena/search") == []


def test_study_accession_lists_its_analyses(server):
    answer = find(server, saved("ena/variants-PRJEB13488.tsv"), Query(accession="PRJEB13488"), limit=100)
    assert sent(server, "/ena/search") == ['study_accession="PRJEB13488" AND analysis_type="SEQUENCE_VARIATION"']
    assert answer.total == 20
    assert {i.details["study_accession"] for i in answer.items} == {"PRJEB13488"}


def test_analysis_accession_with_index_file(server):
    answer = find(server, saved("ena/variants-ERZ290008.tsv"), Query(accession="ERZ290008"))
    assert sent(server, "/ena/search") == ['analysis_accession="ERZ290008"']
    item = answer.items[0]
    assert item.id == "ena-variants:ERZ290008"
    vcf, index = item.files
    assert (vcf.name, vcf.bytes, vcf.md5, vcf.format) == (
        "WA_RM_2_T4.de_novo.vcf.gz",
        3539,
        "36052d147021bec68b00bc6c01b516be",
        "vcf.gz",
    )
    assert vcf.url == "https://ftp.sra.ebi.ac.uk/vol1/analysis/ERZ290/ERZ290008/WA_RM_2_T4.de_novo.vcf.gz"
    assert (index.name, index.bytes, index.format) == ("WA_RM_2_T4.de_novo.vcf.gz.tbi", 111, "tbi")


def test_analysis_without_vcf_file_is_left_out(server):
    text = (
        "analysis_accession\tstudy_accession\tscientific_name\ttax_id\tanalysis_title\tsubmitted_ftp\tsubmitted_bytes\tsubmitted_md5\n"
        "ERZ1\tPRJEB1\tS\t4932\tt\tftp.sra.ebi.ac.uk/vol1/analysis/ERZ1/x.txt\t5\t0123456789abcdef0123456789abcdef\n"
    )
    answer = find(server, text, Query(kind=Kind.VARIANTS, organism=Organism(4932, "S")))
    assert answer.items == [] and answer.total == 0


def test_accepts():
    source = EnaVariants()
    assert source.accepts("ERZ290008") and source.accepts("PRJEB13488")
    assert not source.accepts("SRR1")


def test_analysis_with_bad_file_metadata_is_left_out_with_a_note(server):
    header, first, second, *_ = saved("ena/variants-4932.tsv").strip().splitlines()
    columns = header.split("\t")
    broken = second.split("\t")
    broken[columns.index("submitted_md5")] = "aa;bb;cc;dd;ee;ff"
    answer = find(server, "\n".join([header, first, "\t".join(broken)]) + "\n", Query(kind=Kind.VARIANTS, organism=Organism(4932, "S")))
    accession = broken[columns.index("analysis_accession")]
    assert [i.accession for i in answer.items] == [first.split("\t")[columns.index("analysis_accession")]]
    assert answer.notes[0].startswith(f"{accession} is left out: ENA lists ")


def test_more_analyses_than_the_limit_are_refused_before_the_rows_are_read(server):
    import pytest

    from biodbcore.errors import UsageError

    server.add("/ena/count", handler=lambda q: "count\n100001\n")
    with pytest.raises(UsageError, match="100,001 variant analyses match. The limit is 100,000."):
        EnaVariants(portal=f"{server.url}/ena").find(Query(kind=Kind.VARIANTS, organism=Organism(1, "root")), Client(rates={"127.0.0.1": 1000.0}), 10)
    assert sent(server, "/ena/search") == []


def test_an_exact_analysis_with_bad_file_metadata_is_a_source_error(server):
    import pytest

    from biodbcore.errors import SourceError

    header, row = saved("ena/variants-ERZ290008.tsv").strip().splitlines()
    columns = header.split("\t")
    broken = row.split("\t")
    broken[columns.index("submitted_md5")] = "aa;bb;cc"
    with pytest.raises(SourceError, match=r"^ENA lists 2 files with 2 sizes and 3 MD5 values"):
        find(server, "\n".join([header, "\t".join(broken)]) + "\n", Query(accession="ERZ290008"))


def test_a_study_with_more_analyses_than_the_limit_is_refused_before_the_rows_are_read(server):
    import pytest

    from biodbcore.errors import UsageError

    server.add("/ena/count", handler=lambda q: "count\n100001\n")
    with pytest.raises(UsageError, match="100,001 variant analyses match. The limit is 100,000."):
        EnaVariants(portal=f"{server.url}/ena").find(Query(accession="PRJEB13488"), Client(rates={"127.0.0.1": 1000.0}), 1)
    assert sent(server, "/ena/count") == ['study_accession="PRJEB13488" AND analysis_type="SEQUENCE_VARIATION"']
    assert sent(server, "/ena/search") == []
