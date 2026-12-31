import gzip

import pytest

from biodbcore import core
from biodbcore.http import Client
from biodbcore.organism import Resolver

pytestmark = pytest.mark.live
LIMIT = 200 * 10**6
SMALL_RUN = "SRR28829774"


@pytest.fixture(scope="module")
def client():
    return Client()


@pytest.fixture(scope="module")
def downloaded():
    total = []
    yield total
    assert sum(total) < LIMIT


def test_name_resolution(client):
    assert Resolver().resolve(client, organism="Saccharomyces cerevisiae").taxonomy_id == 4932


def test_klebsiella_reference(client):
    result = core.find(kind="genome", taxonomy_id=573, client=client)
    assert result.items[0].accession == "GCF_000240185.1"


def test_yeast_reference_genome_with_ncbi_md5(client, tmp_path, downloaded):
    result = core.find(kind="genome", organism="Saccharomyces cerevisiae", client=client)
    item = result.items[0]
    assert item.id == "ncbi-genomes:GCF_000146045.2" and item.reference
    fetched = core.fetch(item.id, outdir=tmp_path, client=client)
    record = fetched.files[0].record
    assert record["md5_actual"] == "88c38b957b721dfc50e6c4df03b6242e"
    assert record["check"] == "md5"
    downloaded.append(record["bytes"])


def test_small_ena_run_with_md5(client, tmp_path, downloaded):
    fetched = core.fetch(f"ena-reads:{SMALL_RUN}", outdir=tmp_path, client=client)
    assert [outcome.path.name for outcome in fetched.files] == [f"{SMALL_RUN}_1.fastq.gz", f"{SMALL_RUN}_2.fastq.gz"]
    for outcome in fetched.files:
        assert outcome.record["check"] == "md5"
        assert outcome.record["md5_actual"] == outcome.record["md5_expected"]
        downloaded.append(outcome.record["bytes"])


def test_erz290008_vcf(client, tmp_path, downloaded):
    fetched = core.fetch("ena-variants:ERZ290008", outdir=tmp_path, client=client)
    vcf = fetched.files[0].record
    assert vcf["bytes"] == 3539
    assert vcf["md5_actual"] == vcf["md5_expected"] == "36052d147021bec68b00bc6c01b516be"
    downloaded.extend(outcome.record["bytes"] for outcome in fetched.files)


def test_no_variants_for_e_coli(client):
    result = core.find(kind="variants", taxonomy_id=562, client=client)
    assert (result.items, result.warnings) == ([], [])
    assert result.message == "No variants found for Escherichia coli (562) in ena-variants."


def residues(path):
    columns, seen = [], set()
    with gzip.open(path, "rt") as lines:
        for line in lines:
            if line.startswith("_atom_site."):
                columns.append(line.strip().removeprefix("_atom_site."))
            elif line.startswith(("ATOM ", "HETATM ")) and columns:
                row = dict(zip(columns, line.split()))
                if row["group_PDB"] == "ATOM":
                    seen.add((row["label_asym_id"], row["label_seq_id"]))
    return seen


def test_p00330_has_348_residues(client, tmp_path, downloaded):
    fetched = core.fetch("uniprot:P00330", outdir=tmp_path, client=client)
    (outcome,) = fetched.files
    fasta = gzip.decompress(outcome.path.read_bytes()).decode().splitlines()
    assert fasta[0].startswith(">sp|P00330|ADH1_YEAST")
    assert len("".join(fasta[1:])) == 348
    assert (outcome.record["check"], outcome.record["checksum"]) == ("gzip", "none from source")
    downloaded.append(outcome.record["bytes"])


def test_reviewed_yeast_proteins_match_the_uniprot_count(client, tmp_path, downloaded):
    result = core.find(kind="protein", taxonomy_id=559292, client=client)
    (item,) = result.items
    fetched = core.fetch(item.id, outdir=tmp_path, client=client)
    (outcome,) = fetched.files
    sequences = gzip.decompress(outcome.path.read_bytes()).count(b"\n>") + 1
    assert sequences == item.details["proteins"] > 6000
    downloaded.append(outcome.record["bytes"])


def test_alphafold_model_of_p00330(client, tmp_path, downloaded):
    result = core.find(kind="structure", accession="P00330", client=client)
    ids = [item.id for item in result.items]
    assert ids[0] == "alphafold:AF-P00330-F1" and "rcsb:4W6Z" in ids
    fetched = core.fetch("alphafold:AF-P00330-F1", outdir=tmp_path, client=client)
    (outcome,) = fetched.files
    assert (outcome.record["check"], outcome.record["checksum"]) == ("gzip", "none from source")
    assert len(residues(outcome.path)) == 348
    downloaded.append(outcome.record["bytes"])


def test_rcsb_entry_4w6z(client, tmp_path, downloaded):
    fetched = core.fetch("rcsb:4W6Z", outdir=tmp_path, client=client)
    (outcome,) = fetched.files
    assert (outcome.record["check"], outcome.record["checksum"]) == ("gzip", "none from source")
    assert len(residues(outcome.path)) > 1000
    downloaded.append(outcome.record["bytes"])


def test_unknown_protein_accession_and_organism_without_reviewed_proteins(client):
    unknown = core.find(accession="A0A000ZZZ9", client=client)
    assert unknown.message == "Nothing found for A0A000ZZZ9 in uniprot, alphafold, rcsb."
    empty = core.find(kind="protein", taxonomy_id=1000, client=client)
    assert empty.items == [] and empty.notes[0].startswith("UniProt lists no reviewed proteins for ")


def test_mcp_stdio_client_finds_and_fetches_the_yeast_genome(tmp_path, downloaded):
    import json
    import shutil

    import anyio
    from mcp import Client as McpClient, StdioServerParameters

    stdout = tmp_path / "stdout.jsonl"
    server = StdioServerParameters(
        command="sh",
        args=["-c", f"{shutil.which('biodbcore')} serve | tee {stdout}"],
        env={"BIODBCORE_DATA_DIR": str(tmp_path / "data"), "PATH": "/usr/local/bin:/usr/bin:/bin"},
    )

    async def go():
        async with McpClient(server) as client:
            tools = sorted(tool.name for tool in (await client.list_tools()).tools)
            found = await client.call_tool("find_data", {"kind": "genome", "organism": "Saccharomyces cerevisiae"})
            fetched = await client.call_tool("fetch_data", {"item": "ncbi-genomes:GCF_000146045.2"})
            return tools, found, fetched

    tools, found, fetched = anyio.run(go)
    assert tools == ["blast_local", "fetch_data", "find_data", "list_sources"]
    assert not found.is_error and not fetched.is_error
    assert json.loads(found.content[0].text)["items"][0]["id"] == "ncbi-genomes:GCF_000146045.2"
    files = json.loads(fetched.content[0].text)["files"]
    assert [f["record"]["check"] for f in files] == ["md5"]
    downloaded.append(files[0]["record"]["bytes"])
    assert all(json.loads(line)["jsonrpc"] == "2.0" for line in stdout.read_text().splitlines())
