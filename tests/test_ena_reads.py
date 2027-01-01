import csv
import io
import random

import pytest

from biodbcore.errors import SourceError, UsageError
from biodbcore.http import Client
from biodbcore.model import Kind, Organism, Query
from biodbcore.sources.ena_reads import EnaReads
from conftest import saved

RANK_FIELDS = "run_accession,library_strategy,instrument_platform,base_count"
YEAST = Organism(4932, "Saccharomyces cerevisiae")


def rows(text):
    return list(csv.DictReader(io.StringIO(text), delimiter="\t"))


def tsv(table):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(table[0].keys()), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(table)
    return out.getvalue()


def full_rows(accessions):
    table = [
        {
            "run_accession": a,
            "fastq_ftp": f"ftp.sra.ebi.ac.uk/vol1/fastq/{a}/{a}.fastq.gz",
            "fastq_bytes": "100",
            "fastq_md5": "0123456789abcdef0123456789abcdef",
            "scientific_name": "Saccharomyces cerevisiae",
            "instrument_platform": "LS454",
            "instrument_model": "454 GS FLX",
            "library_strategy": "WGS",
            "library_layout": "SINGLE",
            "base_count": "1",
            "read_count": "1",
            "study_accession": "PRJNA1",
        }
        for a in accessions
    ]
    return tsv(table)


def serve(server, ranked_text, count=None, seed=0):
    table = rows(ranked_text)
    random.Random(seed).shuffle(table)

    def search(query):
        if query["fields"] == RANK_FIELDS:
            return tsv(table)
        if query["query"].startswith("run_accession="):
            wanted = [part.split('"')[1] for part in query["query"].split(" OR ")]
            return full_rows(wanted)
        raise AssertionError(query)

    server.add("/ena/count", handler=lambda q: f"count\n{len(table) if count is None else count}\n")
    server.add("/ena/search", handler=search)


def find(server, organism=YEAST, limit=10, **filters):
    source = EnaReads(portal=f"{server.url}/ena")
    return source.find(Query(kind=Kind.READS, organism=organism, filters=filters), Client(rates={"127.0.0.1": 1000.0}), limit)


def queries(server, path):
    return [r["query"]["query"] for r in server.requests if r["path"] == path]


def test_same_first_run_for_shuffled_answers(server):
    firsts = set()
    for seed in range(3):
        serve(server, saved("ena/reads-4932-ls454-rank.tsv"), seed=seed)
        answer = find(server)
        firsts.add(answer.items[0].accession)
        assert answer.total == 44
    assert len(firsts) == 1


def test_ranking_order(server):
    table = [
        {"run_accession": "SRR5", "library_strategy": "OTHER", "instrument_platform": "PACBIO_SMRT", "base_count": "9000"},
        {"run_accession": "SRR4", "library_strategy": "WGS", "instrument_platform": "ILLUMINA", "base_count": "900"},
        {"run_accession": "SRR3", "library_strategy": "WGS", "instrument_platform": "PACBIO_SMRT", "base_count": "10"},
        {"run_accession": "SRR2", "library_strategy": "WGS", "instrument_platform": "ILLUMINA", "base_count": "900"},
        {"run_accession": "SRR1", "library_strategy": "Hi-C", "instrument_platform": "ILLUMINA", "base_count": "5"},
        {"run_accession": "SRR6", "library_strategy": "Synthetic-Long-Read", "instrument_platform": "LS454", "base_count": "5"},
    ]
    serve(server, tsv(table))
    assert [i.accession for i in find(server).items] == ["SRR3", "SRR2", "SRR4", "SRR6", "SRR1", "SRR5"]


def test_stop_above_500000_runs(server):
    serve(server, saved("ena/reads-4932-ls454-rank.tsv"), count=500_001)
    with pytest.raises(UsageError, match="500,001 runs match"):
        find(server)
    assert queries(server, "/ena/search") == []


def test_exact_taxon_by_default_and_tree_on_request(server):
    serve(server, saved("ena/reads-4932-ls454-rank.tsv"))
    find(server)
    find(server, include_subtaxa=True)
    assert queries(server, "/ena/count") == ["tax_eq(4932)", "tax_tree(4932)"]


def test_coverage_filter(server):
    serve(server, saved("ena/reads-4932-ls454-rank.tsv"))
    find(server, minimum_coverage=40, maximum_coverage=50, genome_size_ungapped=12_071_326)
    assert queries(server, "/ena/count") == ["tax_eq(4932) AND base_count>=482853040 AND base_count<=603566300"]


def test_coverage_without_genome_size_fails_before_any_request(server):
    serve(server, saved("ena/reads-4932-ls454-rank.tsv"))
    with pytest.raises(UsageError, match="--genome_size_ungapped"):
        find(server, minimum_coverage=40)
    assert server.requests == []


def test_short_platform_name(server):
    serve(server, saved("ena/reads-4932-ls454-rank.tsv"))
    find(server, instrument_platform="pacbio", library_strategy="wgs")
    assert queries(server, "/ena/count") == [
        'tax_eq(4932) AND instrument_platform="PACBIO_SMRT" AND library_strategy="WGS"'
    ]


def test_model_name_is_refused_with_the_valid_list(server):
    with pytest.raises(UsageError) as error:
        find(server, instrument_platform="hiseq")
    assert "Unknown instrument platform: hiseq." in str(error.value)
    assert "ILLUMINA" in str(error.value) and "PACBIO_SMRT" in str(error.value)
    assert server.requests == []


def test_run_by_accession_has_https_files_with_checksums(server):
    text = saved("ena/reads-DRR001833.tsv")
    server.add("/ena/search", handler=lambda q: text)
    source = EnaReads(portal=f"{server.url}/ena")
    answer = source.find(Query(accession="DRR001833"), Client(rates={"127.0.0.1": 1000.0}), 10)
    files = answer.items[0].files
    assert [f.url for f in files] == [
        "https://ftp.sra.ebi.ac.uk/vol1/fastq/DRR001/DRR001833/DRR001833_1.fastq.gz",
        "https://ftp.sra.ebi.ac.uk/vol1/fastq/DRR001/DRR001833/DRR001833_2.fastq.gz",
    ]
    assert [f.bytes for f in files] == [203031877, 195722563]
    assert [f.md5 for f in files] == ["88e5a7fba4cec594339d49fe25c1910e", "676607ccc99e3df6db22329b1856ed69"]
    assert answer.items[0].details["base_count"] == 623457540


def test_zero_runs(server):
    server.add("/ena/count", handler=lambda q: "count\n0\n")
    answer = find(server)
    assert answer.items == [] and answer.total == 0


def test_details_are_asked_in_batches_of_50(server):
    table = [
        {"run_accession": f"SRR{n:07d}", "library_strategy": "WGS", "instrument_platform": "ILLUMINA", "base_count": str(n)}
        for n in range(1, 121)
    ]
    serve(server, tsv(table))
    answer = find(server, limit=120)
    detail_queries = [q for q in queries(server, "/ena/search") if q.startswith("run_accession=")]
    assert [q.count("run_accession=") for q in detail_queries] == [50, 50, 20]
    assert [i.accession for i in answer.items] == [f"SRR{n:07d}" for n in range(120, 0, -1)]


def test_run_list_shorter_than_the_count_is_asked_again_then_an_error(server):
    serve(server, saved("ena/reads-4932-ls454-rank.tsv"), count=50)
    with pytest.raises(SourceError, match=r"^ENA returned 44 of 50 rows for the query tax_eq\(4932\)\. Try again later\.$"):
        find(server)
    assert len([r for r in server.requests if r["path"] == "/ena/search"]) == 2


def test_run_without_details_is_left_out_with_a_note(server):
    table = [
        {"run_accession": f"SRR{n}", "library_strategy": "WGS", "instrument_platform": "ILLUMINA", "base_count": str(n)}
        for n in (1, 2, 3)
    ]
    serve(server, tsv(table))
    search = server.routes["/ena/search"].handler
    server.routes["/ena/search"].handler = lambda q: tsv(rows(search(q))[1:]) if q["fields"] != RANK_FIELDS else search(q)
    answer = find(server, limit=3)
    assert [i.accession for i in answer.items] == ["SRR2", "SRR1"]
    assert answer.notes == ["SRR3 is left out: ENA gave no details for it."]


def test_run_without_files_is_left_out_with_a_note(server):
    table = [
        {"run_accession": f"SRR{n}", "library_strategy": "WGS", "instrument_platform": "ILLUMINA", "base_count": str(n)}
        for n in (1, 2)
    ]
    serve(server, tsv(table))
    search = server.routes["/ena/search"].handler

    def without_files_for_srr2(q):
        answer = search(q)
        if q["fields"] == RANK_FIELDS:
            return answer
        found = rows(answer)
        for row in found:
            if row["run_accession"] == "SRR2":
                row["fastq_ftp"] = row["fastq_bytes"] = row["fastq_md5"] = ""
        return tsv(found)

    server.routes["/ena/search"].handler = without_files_for_srr2
    answer = find(server, limit=2)
    assert [i.accession for i in answer.items] == ["SRR1"]
    assert answer.notes == ["SRR2 is left out: ENA lists no FASTQ files for it."]


def test_coverage_too_large_for_a_number_is_refused():
    with pytest.raises(UsageError, match="Coverage must be a number of 0 or more: 1e"):
        EnaReads().query_text(4932, {"minimum_coverage": 1e308, "genome_size_ungapped": 1000})


def test_decimal_coverage_keeps_the_exact_boundary():
    filters = {"minimum_coverage": 1.1, "maximum_coverage": 1.1, "genome_size_ungapped": 100}
    assert EnaReads().query_text(4932, filters) == "tax_eq(4932) AND base_count>=110 AND base_count<=110"


def _without_files(server, accessions):
    search = server.routes["/ena/search"].handler

    def answer(q):
        found = search(q)
        if q["fields"] == RANK_FIELDS:
            return found
        table = rows(found)
        for row in table:
            if row["run_accession"] in accessions:
                row["fastq_ftp"] = row["fastq_bytes"] = row["fastq_md5"] = ""
        return tsv(table)

    server.routes["/ena/search"].handler = answer


def test_runs_without_files_do_not_use_up_places_in_the_result(server):
    table = [
        {"run_accession": f"SRR{n}", "library_strategy": "WGS", "instrument_platform": "ILLUMINA", "base_count": str(n)}
        for n in (1, 2, 3)
    ]
    serve(server, tsv(table))
    _without_files(server, {"SRR3", "SRR2"})
    answer = find(server, limit=1)
    assert [i.accession for i in answer.items] == ["SRR1"]
    assert answer.total == 3
    assert answer.notes == ["SRR3 is left out: ENA lists no FASTQ files for it.", "SRR2 is left out: ENA lists no FASTQ files for it."]


def test_many_runs_without_files_give_one_count_and_a_bounded_number_of_requests(server):
    table = [
        {"run_accession": f"SRR{n:07d}", "library_strategy": "WGS", "instrument_platform": "ILLUMINA", "base_count": str(n)}
        for n in range(1, 1201)
    ]
    serve(server, tsv(table))
    _without_files(server, {row["run_accession"] for row in table})
    answer = find(server, limit=2)
    detail_queries = [q for q in queries(server, "/ena/search") if q.startswith("run_accession=")]
    assert answer.items == [] and answer.total == 1200 and answer.checked == 1000
    assert len(detail_queries) == 20
    assert answer.notes == [
        "1,000 runs are left out: ENA lists no FASTQ files for them.",
        "Checked the first 1,000 of 1,200 runs for FASTQ files.",
    ]


def test_many_runs_without_details_give_a_bounded_number_of_notes(server):
    table = [
        {"run_accession": f"SRR{n:07d}", "library_strategy": "WGS", "instrument_platform": "ILLUMINA", "base_count": str(n)}
        for n in range(1, 61)
    ]
    serve(server, tsv(table))
    search = server.routes["/ena/search"].handler
    server.routes["/ena/search"].handler = lambda q: search(q).split("\n", 1)[0] + "\n" if q["fields"] != RANK_FIELDS else search(q)
    answer = find(server, limit=2)
    assert answer.items == []
    assert answer.notes == [f"SRR{n:07d} is left out: ENA gave no details for it." for n in range(60, 50, -1)] + [
        "50 more runs are left out for one of the reasons above."
    ]


def test_runs_below_the_last_result_give_no_notes(server):
    table = [
        {"run_accession": f"SRR{n}", "library_strategy": "WGS", "instrument_platform": "ILLUMINA", "base_count": str(n)}
        for n in (1, 2, 3)
    ]
    serve(server, tsv(table))
    _without_files(server, {"SRR1", "SRR2"})
    answer = find(server, limit=1)
    assert [i.accession for i in answer.items] == ["SRR3"]
    assert answer.notes == []
