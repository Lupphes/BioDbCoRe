import json
import subprocess

import pytest

from biodbcore import cli
from biodbcore.http import Client
from biodbcore.organism import Resolver
from biodbcore.sources import ena_reads
from biodbcore.sources.ena_reads import EnaReads
from biodbcore.sources.ena_variants import EnaVariants
from biodbcore.sources.ncbi_genomes import NcbiGenomes
from conftest import saved
from test_ncbi_genomes import serve_ncbi

YEAST_FASTA = "/ncbi-ftp/genomes/all/GCF/000/146/045/GCF_000146045.2_R64/GCF_000146045.2_R64_genomic.fna.gz"


@pytest.fixture
def run(server, capsys):
    server.add("/datasets/taxonomy/taxon/4932", saved("ncbi/taxon-4932.json"))
    server.add("/datasets/taxonomy/taxon/Escherichia coli", saved("ncbi/taxon-562.json"))
    server.add("/datasets/taxonomy/taxon/Morus", saved("ncbi/taxon-Morus.json"))
    sources = [
        NcbiGenomes(api=f"{server.url}/datasets"),
        EnaReads(portal=f"{server.url}/ena"),
        EnaVariants(portal=f"{server.url}/ena"),
    ]

    def _run(*argv):
        code = cli.main(
            list(argv),
            client=Client(rates={"127.0.0.1": 1000.0}),
            sources=sources,
            resolver=Resolver(api=f"{server.url}/datasets"),
        )
        out, err = capsys.readouterr()
        return code, out, err

    return _run


def serve_variants(server, text):
    lines = text.strip().splitlines()
    server.add("/ena/count", handler=lambda q: f"count\n{len(lines) - 1}\n")
    server.add("/ena/search", handler=lambda q: saved("ena/variants-ERZ290008.tsv", server) if "ERZ290008" in q["query"] else text)


def test_genome_table_matches_the_mock(run, server):
    serve_ncbi(server, [4932])
    server.routes[YEAST_FASTA].body = b"x" * 3_843_460
    code, out, err = run("find", "--kind", "genome", "--taxonomy_id", "4932")
    assert code == 0
    assert out == (
        "ITEM                              REFERENCE  FILES  SIZE      CHECKSUM\n"
        "ncbi-genomes:GCF_000146045.2 R64  yes        1      3.8 MB    md5\n"
        "Fetch with: biodbcore fetch ncbi-genomes:GCF_000146045.2 --outdir <folder>\n"
    )


def test_nothing_found_matches_the_mock(run, server):
    serve_variants(server, saved("ena/variants-562.tsv"))
    code, out, err = run("find", "--kind", "variants", "--organism", "Escherichia coli")
    assert (code, out) == (0, "No variants found for Escherichia coli (562) in ena-variants.\n")


def test_json_output_parses(run, server):
    serve_ncbi(server, [4932])
    code, out, err = run("find", "--kind", "genome", "--taxonomy_id", "4932", "--json")
    data = json.loads(out)
    assert code == 0
    assert data["items"][0]["id"] == "ncbi-genomes:GCF_000146045.2"
    assert data["items"][0]["details"]["genome_size"] == 12071326


def test_find_by_positional_accession(run, server):
    serve_variants(server, saved("ena/variants-ERZ290008.tsv"))
    code, out, err = run("find", "ERZ290008", "--json")
    files = json.loads(out)["items"][0]["files"]
    assert code == 0
    assert (files[0]["name"], files[0]["bytes"], files[0]["format"], files[0]["md5"] is not None) == (
        "WA_RM_2_T4.de_novo.vcf.gz",
        3539,
        "vcf.gz",
        True,
    )


def test_several_taxa_exit_2_with_candidates(run):
    code, out, err = run("find", "--kind", "genome", "--organism", "Morus")
    assert code == 2
    assert "3497" in out and "37577" in out
    assert "matches several taxa" in err


def test_invalid_input_exits_2(run):
    code, out, err = run("find", "--kind", "reads", "--taxonomy_id", "4932", "--instrument_platform", "hiseq")
    assert code == 2
    assert out == ""
    assert "Unknown instrument platform: hiseq." in err


def test_unknown_accession_exits_2(run):
    code, out, err = run("find", "XYZ123")
    assert code == 2 and "Unknown accession: XYZ123" in err


def test_fetch_checksum_failure_exits_1(run, server, tmp_path):
    text = saved("ena/variants-ERZ290008.tsv", server)
    server.add("/ena/search", handler=lambda q: text)
    server.add("/ena-ftp/vol1/analysis/ERZ290/ERZ290008/WA_RM_2_T4.de_novo.vcf.gz", b"y" * 3539)
    code, out, err = run("fetch", "ena-variants:ERZ290008", "--outdir", str(tmp_path))
    assert code == 1
    assert "Checksum mismatch for WA_RM_2_T4.de_novo.vcf.gz: expected 36052d147021bec68b00bc6c01b516be" in err


def test_fetch_size_limit_exits_2(run, server, tmp_path):
    text = saved("ena/variants-ERZ290008.tsv", server)
    server.add("/ena/search", handler=lambda q: text)
    code, out, err = run("fetch", "ena-variants:ERZ290008", "--outdir", str(tmp_path), "--max_bytes", "1kB")
    assert code == 2
    assert "Refused: ERZ290008 has 2 files, 3.6 kB in total. The limit is 1 kB." in err
    assert "To fetch it, add --max_bytes 4kB." in err


def test_fetch_then_already_present(run, server, tmp_path):
    import gzip

    vcf = gzip.compress(b"##fileformat=VCFv4.2\n")
    index = b"i" * 111
    import hashlib

    text = saved("ena/variants-ERZ290008.tsv", server)
    text = text.replace("3539;111", f"{len(vcf)};111")
    text = text.replace("36052d147021bec68b00bc6c01b516be", hashlib.md5(vcf).hexdigest())
    text = text.replace("52bdb764f826f2773805747ee65290f6", hashlib.md5(index).hexdigest())
    server.add("/ena/search", handler=lambda q: text)
    server.add("/ena-ftp/vol1/analysis/ERZ290/ERZ290008/WA_RM_2_T4.de_novo.vcf.gz", vcf)
    server.add("/ena-ftp/vol1/analysis/ERZ290/ERZ290008/WA_RM_2_T4.de_novo.vcf.gz.tbi", index)
    code, out, err = run("fetch", "ena-variants:ERZ290008", "--outdir", str(tmp_path))
    assert code == 0
    folder = tmp_path / "variants" / "ERZ290008"
    assert out.splitlines() == [
        f"downloaded       {folder}/WA_RM_2_T4.de_novo.vcf.gz  md5",
        f"downloaded       {folder}/WA_RM_2_T4.de_novo.vcf.gz.tbi  md5",
    ]
    assert "Downloading WA_RM_2_T4.de_novo.vcf.gz" in err
    code, out, err = run("fetch", "ena-variants:ERZ290008", "--outdir", str(tmp_path), "--json")
    assert [f["status"] for f in json.loads(out)["files"]] == ["present", "present"]


def test_sources_lists_the_built_in_sources(run):
    code, out, err = run("sources")
    assert code == 0
    assert out.splitlines() == ["NAME          KIND", "ena-reads     reads", "ena-variants  variants", "ncbi-genomes  genome"]


def test_help_lists_the_commands_and_no_mode():
    run = subprocess.run(["biodbcore", "--help"], capture_output=True, text=True)
    assert run.returncode == 0
    for command in ("find", "fetch", "serve", "sources"):
        assert command in run.stdout
    assert "--mode" not in run.stdout
    assert "blast" not in run.stdout


def test_failed_only_source_exits_1(run, server):
    server.add("/ena/count", b"Invalid query", status=400)
    code, out, err = run("find", "--kind", "variants", "--organism", "Escherichia coli")
    assert (code, out) == (1, "")
    assert err.startswith("ena-variants failed: ENA answered HTTP 400")
    assert "No variants found" not in err


@pytest.mark.parametrize(
    "argv",
    [
        ("find", "--kind", "genome", "--organism", "Saccharomyces cerevisiae", "--instrument_platform", "ILLUMINA"),
        ("find", "ERZ290008", "--minimum_coverage", "10"),
    ],
)
def test_read_filters_outside_a_reads_search_exit_2(run, server, argv):
    code, out, err = run(*argv)
    assert (code, out) == (2, "")
    assert err.startswith("Read filters apply only to reads found by organism or taxonomy id: ")
    assert server.requests == []


def test_two_different_accessions_exit_2(run, server):
    code, out, err = run("find", "ERZ290008", "--accession", "SRR28829774")
    assert (code, out, err) == (2, "", "Give the accession once: ERZ290008 or SRR28829774.\n")
    assert server.requests == []


def test_zero_coverage_is_kept(run, server):
    server.add("/ena/count", handler=lambda q: "count\n0\n")
    argv = ("--kind", "reads", "--taxonomy_id", "4932", "--maximum_coverage", "0", "--genome_size_ungapped", "100")
    code, out, err = run("find", *argv)
    assert code == 0
    assert [r["query"]["query"] for r in server.requests if r["path"] == "/ena/count"] == ["tax_eq(4932) AND base_count<=0"]


@pytest.mark.parametrize("value", ["nan", "inf", "-1"])
def test_coverage_must_be_a_finite_number_of_0_or_more(run, server, value):
    argv = ("--kind", "reads", "--taxonomy_id", "4932", "--minimum_coverage", value, "--genome_size_ungapped", "100")
    code, out, err = run("find", *argv)
    assert (code, out) == (2, "")
    assert err == f"Coverage must be a number of 0 or more: {float(value)}.\n"


def test_outdir_that_is_a_file_exits_1_with_a_message(run, server, tmp_path):
    serve_variants(server, saved("ena/variants-ERZ290008.tsv", server))
    blocker = tmp_path / "file"
    blocker.write_text("x")
    code, out, err = run("fetch", "ena-variants:ERZ290008", "--outdir", str(blocker))
    assert (code, out) == (1, "")
    assert err.startswith("Cannot write ") and "Traceback" not in err


def test_kind_that_does_not_match_the_accession_exits_2(run, server):
    code, out, err = run("find", "--kind", "variants", "GCF_000146045.2")
    assert (code, out, err) == (2, "", "GCF_000146045.2 is genome data, not variants.\n")
    assert server.requests == []


@pytest.mark.parametrize(
    "argv,message",
    [
        (("--minimum_coverage", "5", "--genome_size_ungapped", "-100"), "The genome size must be 1 base or more: -100."),
        (("--minimum_coverage", "50", "--maximum_coverage", "5", "--genome_size_ungapped", "100"), "The minimum coverage 50.0 is above the maximum 5.0."),
    ],
)
def test_coverage_bounds_exit_2(run, server, argv, message):
    code, out, err = run("find", "--kind", "reads", "--taxonomy_id", "4932", *argv)
    assert (code, out, err) == (2, "", message + "\n")


def test_notes_are_shown_when_no_item_is_left(run, server):
    server.add("/ena/count", handler=lambda q: "count\n1\n")
    rank = "run_accession\tlibrary_strategy\tinstrument_platform\tbase_count\nSRR1\tWGS\tILLUMINA\t10\n"
    server.add("/ena/search", handler=lambda q: rank if q["fields"].startswith("run_accession,library") else "")
    code, out, err = run("find", "--kind", "reads", "--taxonomy_id", "4932")
    assert (code, out) == (0, "SRR1 is left out: ENA gave no details for it.\n")


@pytest.mark.parametrize(
    "argv,name",
    [
        (("find", "--kind", "genome", "--organism", "Saccharomyces", "cerevisiae"), "Saccharomyces cerevisiae"),
        (("find", "--organism=Saccharomyces", "cerevisiae", "--kind", "genome"), "Saccharomyces cerevisiae"),
        (("find", "--kind", "genome", "--organism", "Escherichia", "coli", "K-12"), "Escherichia coli K-12"),
        (("find", "--kind", "genome", "--org", "Saccharomyces", "cerevisiae"), "Saccharomyces cerevisiae"),
    ],
)
def test_unquoted_organism_name_asks_for_quotes(run, server, argv, name):
    code, out, err = run(*argv)
    assert (code, out) == (2, "")
    assert err == f'The organism name has a space. Put it in quotes:\n  biodbcore find --kind genome --organism "{name}"\n'
    assert server.requests == []


@pytest.mark.parametrize("progress_from,expected", [(1, "Ranking 1 runs from ENA. A long list can take minutes.\n"), (2, "")])
def test_long_reads_ranking_prints_a_progress_line_on_stderr(run, server, monkeypatch, progress_from, expected):
    monkeypatch.setattr(ena_reads, "PROGRESS_FROM", progress_from)
    server.add("/ena/count", handler=lambda q: "count\n1\n")
    rank = "run_accession\tlibrary_strategy\tinstrument_platform\tbase_count\nSRR1\tWGS\tILLUMINA\t10\n"
    server.add("/ena/search", handler=lambda q: rank if q["fields"].startswith("run_accession,library") else "")
    code, out, err = run("find", "--kind", "reads", "--taxonomy_id", "4932")
    assert (code, out, err) == (0, "SRR1 is left out: ENA gave no details for it.\n", expected)


def test_serve_without_data_folder_exits_2_and_does_not_start(monkeypatch, capsys):
    pytest.importorskip("mcp")
    from biodbcore import server

    monkeypatch.delenv("BIODBCORE_DATA_DIR", raising=False)
    monkeypatch.setattr(server, "serve", lambda: pytest.fail("the server started"))
    assert cli.main(["serve"]) == 2
    assert capsys.readouterr().err == "No data folder. Add --outdir or set BIODBCORE_DATA_DIR.\n"
