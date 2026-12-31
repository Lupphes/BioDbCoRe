import gzip
import hashlib
import json
import os
import subprocess
import sys

import anyio
import pytest

pytest.importorskip("mcp")

from mcp import Client

from biodbcore import blast, core, toolset
from biodbcore.errors import SourceError, UsageError
from biodbcore.http import Client as HttpClient
from biodbcore.server import build_server
from biodbcore.sources.ena_variants import EnaVariants
from biodbcore.organism import Resolver
from conftest import saved
from proteins import protein_sources, serve_proteins

VCF_PATH = "/ena-ftp/vol1/analysis/ERZ290/ERZ290008/WA_RM_2_T4.de_novo.vcf.gz"
VCF_LINE = b"chrI\t100\t.\tA\tG\t50\tPASS\t.\n"
RECORD_KEYS = {
    "item", "source", "accession", "url", "bytes", "md5_expected", "md5_actual", "check", "checksum", "fetched_at", "biodbcore_version",
    "query",
}


def serve_erz(server, vcf=None, title=None, **route):
    vcf = vcf if vcf is not None else gzip.compress(b"##fileformat=VCFv4.2\n" + VCF_LINE * 2000)
    index = b"i" * 111
    text = saved("ena/variants-ERZ290008.tsv", server)
    text = text.replace("3539;111", f"{len(vcf)};111")
    text = text.replace("36052d147021bec68b00bc6c01b516be", hashlib.md5(vcf).hexdigest())
    text = text.replace("52bdb764f826f2773805747ee65290f6", hashlib.md5(index).hexdigest())
    if title is not None:
        text = text.replace("De_novo_variant_detection_33", title)
    server.add("/ena/search", handler=lambda q: text)
    server.add(VCF_PATH, vcf, **route)
    server.add(VCF_PATH + ".tbi", index)
    return vcf


def local_server(server):
    return build_server(client=HttpClient(rates={"127.0.0.1": 1000.0}), sources=[EnaVariants(portal=f"{server.url}/ena")])


def call(mcp_server, name, arguments=None):
    async def go():
        async with Client(mcp_server) as client:
            return await client.call_tool(name, arguments or {})

    return anyio.run(go)


def text_of(result):
    return "".join(block.text for block in result.content)


def test_tool_names_and_descriptions():
    async def go():
        async with Client(build_server(sources=[])) as client:
            return (await client.list_tools()).tools

    tools = {tool.name: tool.description for tool in anyio.run(go)}
    assert tools == {
        "find_data": toolset.FIND_DESCRIPTION,
        "fetch_data": toolset.FETCH_DESCRIPTION,
        "list_sources": toolset.SOURCES_DESCRIPTION,
        "blast_local": toolset.BLAST_DESCRIPTION,
    }


def test_every_argument_has_its_description():
    async def go():
        async with Client(build_server(sources=[])) as client:
            return (await client.list_tools()).tools

    for tool in anyio.run(go):
        for name, schema in tool.input_schema["properties"].items():
            assert schema["description"] == toolset.ARGUMENTS[name], (tool.name, name)
    assert "instrument_platform" in toolset.ARGUMENTS["filters"]


def test_calls_share_one_http_client(monkeypatch):
    seen = []
    monkeypatch.setattr(toolset, "find_data", lambda **arguments: seen.append(arguments["client"]) or {})
    mcp_server = build_server(sources=[])
    call(mcp_server, "find_data", {"accession": "ERZ290008"})
    call(mcp_server, "find_data", {"accession": "ERZ290009"})
    assert isinstance(seen[0], HttpClient) and seen[0] is seen[1]


def test_unknown_read_filter_is_a_tool_error():
    result = call(build_server(sources=[]), "find_data", {"kind": "reads", "taxonomy_id": 4932, "filters": {"platform": "ILLUMINA"}})
    assert result.is_error
    assert text_of(result).startswith("Unknown read filter: platform. Valid names: ")


def test_unwritable_data_folder_gives_the_cli_text(server, tmp_path, monkeypatch):
    blocker = tmp_path / "afile"
    blocker.write_text("")
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(blocker / "sub"))
    serve_erz(server)
    result = call(local_server(server), "fetch_data", {"item": "ena-variants:ERZ290008"})
    assert result.is_error
    assert text_of(result) == f"Cannot write {blocker / 'sub' / 'variants' / 'ERZ290008'}: Not a directory."


def test_find_data_by_accession(server):
    serve_erz(server)
    result = call(local_server(server), "find_data", {"accession": "ERZ290008"})
    assert not result.is_error
    data = json.loads(text_of(result))
    assert [item["id"] for item in data["items"]] == ["ena-variants:ERZ290008"]
    assert data["total"] == 1


def test_fetch_result_holds_paths_and_records_not_content(server, tmp_path, monkeypatch):
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))
    serve_erz(server)
    result = call(local_server(server), "fetch_data", {"item": "ena-variants:ERZ290008"})
    assert not result.is_error
    text = text_of(result)
    data = json.loads(text)
    vcf = tmp_path / "variants" / "ERZ290008" / "WA_RM_2_T4.de_novo.vcf.gz"
    assert [f["path"] for f in data["files"]] == [str(vcf), str(vcf) + ".tbi"]
    assert [f["record"]["check"] for f in data["files"]] == ["md5", "md5"]
    assert vcf.exists()
    assert "chrI" not in text and "fileformat" not in text
    assert sorted(data) == ["files", "item"]
    assert [sorted(f) for f in data["files"]] == [["path", "record", "status"]] * 2
    assert [set(f["record"]) for f in data["files"]] == [RECORD_KEYS] * 2
    assert [f["record"]["query"] for f in data["files"]] == [{"item": "ena-variants:ERZ290008"}] * 2


def test_source_text_is_cut_to_200_characters(server):
    serve_erz(server, title="x" * 500)
    data = json.loads(text_of(call(local_server(server), "find_data", {"accession": "ERZ290008"})))
    assert data["items"][0]["title"] == "x" * 200
    assert data["items"][0]["details"]["analysis_title"] == "x" * 200


def test_subfolder_outside_the_data_folder_is_refused(server, tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(data_dir))
    serve_erz(server)
    result = call(local_server(server), "fetch_data", {"item": "ena-variants:ERZ290008", "subfolder": "../outside"})
    assert result.is_error
    assert text_of(result) == "Refused: ../outside is a path outside the data folder."
    assert sorted(p.name for p in tmp_path.iterdir()) == ["data"] and not any(data_dir.iterdir())
    assert server.requests == []


def test_size_limit_is_a_tool_error_with_the_cli_text(server, tmp_path, monkeypatch):
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))
    serve_erz(server, vcf=b"v" * 3539)
    result = call(local_server(server), "fetch_data", {"item": "ena-variants:ERZ290008", "max_bytes": "1kB"})
    assert result.is_error
    assert text_of(result) == "Refused: ERZ290008 has 2 files, 3.6 kB in total. The limit is 1 kB.\nOnly the user can raise the limit, with the setting BIODBCORE_MAX_BYTES."
    assert not any(tmp_path.iterdir())


def test_max_bytes_cannot_raise_the_setting(server, tmp_path, monkeypatch):
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BIODBCORE_MAX_BYTES", "1kB")
    serve_erz(server, vcf=b"v" * 3539)
    result = call(local_server(server), "fetch_data", {"item": "ena-variants:ERZ290008", "max_bytes": "1GB"})
    assert result.is_error
    assert text_of(result) == "Refused: ERZ290008 has 2 files, 3.6 kB in total. The limit is 1 kB.\nOnly the user can raise the limit, with the setting BIODBCORE_MAX_BYTES."
    assert not any(tmp_path.iterdir())


def test_nothing_found_is_a_tool_error(server):
    server.add("/ena/search", handler=lambda q: "\t".join(["analysis_accession", *q["fields"].split(",")]) + "\n")
    result = call(local_server(server), "find_data", {"accession": "ERZ999999"})
    assert result.is_error
    assert text_of(result) == "Nothing found for ERZ999999 in ena-variants."


def test_list_sources(server):
    data = json.loads(text_of(call(local_server(server), "list_sources")))
    assert data == {"sources": [{"name": "ena-variants", "kind": "variants"}], "tools": ["blast-local"]}



def test_progress_rises_over_the_files_of_one_call(server, tmp_path, monkeypatch):
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))
    vcf = serve_erz(server)
    seen = []

    async def go():
        async with Client(local_server(server)) as client:

            async def progress(done, total, message):
                seen.append((done, total, message))

            return await client.call_tool("fetch_data", {"item": "ena-variants:ERZ290008"}, progress_callback=progress)

    assert not anyio.run(go).is_error
    done = [d for d, _, _ in seen]
    assert done == sorted(set(done))
    assert seen[-1] == (len(vcf) + 111, len(vcf) + 111, "WA_RM_2_T4.de_novo.vcf.gz.tbi")
    assert {total for _, total, _ in seen} == {len(vcf) + 111}

def test_cancelled_fetch_resumes_on_the_next_call(server, tmp_path, monkeypatch):
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))
    vcf = serve_erz(server, vcf=gzip.compress(os.urandom(400_000), compresslevel=0), chunk_size=4096, chunk_delay=0.02)
    part = tmp_path / "variants" / "ERZ290008" / "WA_RM_2_T4.de_novo.vcf.gz.part"
    mcp_server = local_server(server)
    seen = []

    async def go():
        async with Client(mcp_server) as client:
            with anyio.CancelScope() as scope:

                async def progress(done, total, message):
                    seen.append((done, total, message))
                    if done >= 100_000:
                        scope.cancel()

                await client.call_tool("fetch_data", {"item": "ena-variants:ERZ290008"}, progress_callback=progress)
            assert scope.cancelled_caught
            await anyio.sleep(0.5)
            received = part.stat().st_size
            server.routes[VCF_PATH].chunk_size = 0
            result = await client.call_tool("fetch_data", {"item": "ena-variants:ERZ290008"})
            return received, result

    received, result = anyio.run(go)
    assert seen and seen[0][1] == len(vcf) + 111 and seen[0][2] == "WA_RM_2_T4.de_novo.vcf.gz"
    assert 0 < received < len(vcf)
    assert not result.is_error
    ranges = [r["headers"].get("Range") for r in server.requests if r["path"] == VCF_PATH]
    assert ranges[-1] == f"bytes={received}-"
    vcf_file = tmp_path / "variants" / "ERZ290008" / "WA_RM_2_T4.de_novo.vcf.gz"
    assert vcf_file.read_bytes() == vcf


def test_stdio_session_writes_only_json_rpc_to_stdout(tmp_path):
    from mcp.types import LATEST_PROTOCOL_VERSION

    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": LATEST_PROTOCOL_VERSION, "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "find_data", "arguments": {"accession": "XYZ123"}}},
    ]
    env = {**os.environ, "BIODBCORE_DATA_DIR": str(tmp_path)}
    command = [sys.executable, "-c", "from biodbcore.cli import main; raise SystemExit(main())", "serve"]
    child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    try:
        for message in messages:
            child.stdin.write(json.dumps(message) + "\n")
        child.stdin.flush()
        parsed = []
        while not any(m.get("id") == 3 for m in parsed):
            line = child.stdout.readline()
            assert line, child.stderr.read()
            parsed.append(json.loads(line))
        child.stdin.close()
        assert child.wait(timeout=30) == 0
        parsed += [json.loads(line) for line in child.stdout.read().splitlines()]
    finally:
        child.kill()
    assert all(m["jsonrpc"] == "2.0" for m in parsed)
    answers = {m["id"]: m for m in parsed if "id" in m}
    assert sorted(t["name"] for t in answers[2]["result"]["tools"]) == ["blast_local", "fetch_data", "find_data", "list_sources"]
    assert answers[3]["result"]["isError"] is True
    assert answers[3]["result"]["content"][0]["text"].startswith("Unknown accession: XYZ123")


def test_nothing_found_keeps_the_warnings_of_failed_sources(monkeypatch):
    found = core.FindResult("genome", searched=["g", "h"], warnings=["h failed: h is down"], message="No genome found for X in g, h.")
    monkeypatch.setattr(core, "find", lambda **arguments: found)
    with pytest.raises(UsageError) as error:
        toolset.find_data(kind="genome", organism="X")
    assert str(error.value) == "Warning: h failed: h is down\nNo genome found for X in g, h."


def test_nothing_found_keeps_the_notes_of_the_sources(monkeypatch):
    note = "UniProt lists no reviewed proteins for taxonomy id 562."
    found = core.FindResult("protein", searched=["uniprot"], notes=[note], message="No protein found for X in uniprot.")
    monkeypatch.setattr(core, "find", lambda **arguments: found)
    with pytest.raises(UsageError) as error:
        toolset.find_data(kind="protein", organism="X")
    assert str(error.value) == f"{note}\nNo protein found for X in uniprot."


def test_max_results_may_be_null(server):
    serve_erz(server)
    result = call(local_server(server), "find_data", {"accession": "ERZ290008", "max_results": None})
    assert not result.is_error


def protein_server(server):
    server.add("/datasets/taxonomy/taxon/562", saved("ncbi/taxon-562.json"))
    server.add("/datasets/taxonomy/taxon/4932", saved("ncbi/taxon-4932.json"))
    return build_server(
        client=HttpClient(rates={"127.0.0.1": 1000.0}),
        sources=protein_sources(server),
        resolver=Resolver(api=f"{server.url}/datasets"),
    )


def test_find_data_refuses_more_than_100_results(server):
    result = call(local_server(server), "find_data", {"accession": "ERZ999999", "max_results": 101})
    assert (result.is_error, text_of(result)) == (True, "max_results must be at most 100.")
    assert server.requests == []


def test_find_data_for_protein_and_structure(server):
    serve_proteins(server)
    tools = protein_server(server)
    found = json.loads(text_of(call(tools, "find_data", {"kind": "structure", "accession": "P00330"})))
    assert [i["id"] for i in found["items"]][:2] == ["alphafold:AF-P00330-F1", "rcsb:7NTM"]
    assert "rcsb:4W6Z" in [i["id"] for i in found["items"]]
    found = json.loads(text_of(call(tools, "find_data", {"kind": "protein", "taxonomy_id": 4932})))
    assert [(i["id"], i["label"]) for i in found["items"]] == [("uniprot:reviewed-4932", "3 proteins")]


def test_fetch_data_for_protein_and_structure_names_the_check(server, tmp_path, monkeypatch):
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))
    serve_proteins(server)
    tools = protein_server(server)
    for item in ("uniprot:P00330", "alphafold:AF-P00330-F1", "rcsb:4W6Z"):
        result = call(tools, "fetch_data", {"item": item})
        assert result.is_error is False
        (outcome,) = json.loads(text_of(result))["files"]
        assert (outcome["status"], outcome["record"]["check"], outcome["record"]["checksum"]) == ("downloaded", "gzip", "none from source")
        assert outcome["record"]["md5_expected"] is None and len(outcome["record"]["md5_actual"]) == 32


@pytest.mark.parametrize(
    "arguments,message",
    [
        ({"accession": "A0A000ZZZ9"}, "Nothing found for A0A000ZZZ9 in uniprot, alphafold, rcsb."),
        ({"accession": "1AAA"}, "Nothing found for 1AAA in rcsb."),
        (
            {"kind": "protein", "taxonomy_id": 562},
            "UniProt lists no reviewed proteins for Escherichia coli (562).\nNo protein found for Escherichia coli (562) in uniprot.",
        ),
        (
            {"kind": "structure", "taxonomy_id": 562},
            "Structures are found by UniProt accession or PDB id, not by organism. BioDbCoRe does not map gene or protein names to UniProt accessions: give the accession, for example P00330.",
        ),
    ],
)
def test_proteins_and_structures_not_found_are_tool_errors(server, arguments, message):
    serve_proteins(server)
    result = call(protein_server(server), "find_data", arguments)
    assert result.is_error is True
    assert text_of(result) == message


def test_long_warnings_are_cut(monkeypatch):
    warning = "rcsb failed: " + "x" * 400
    found = core.FindResult("structure", searched=["rcsb"], warnings=[warning], message="Nothing found for P1 in rcsb.")
    monkeypatch.setattr(core, "find", lambda **arguments: found)
    with pytest.raises(UsageError) as error:
        toolset.find_data(accession="P1")
    assert str(error.value) == f"Warning: {warning[:200]}\nNothing found for P1 in rcsb."
    found.message = ""
    assert toolset.find_data(accession="P1")["warnings"] == [warning[:200]]


def test_long_source_errors_and_notes_are_cut(monkeypatch):
    first, second, note = "rcsb: " + "x" * 400, "alphafold: " + "y" * 400, "RCSB gave no details for " + "z" * 400

    def failing(**arguments):
        raise SourceError(f"{first}\n{second}")

    monkeypatch.setattr(core, "find", failing)
    with pytest.raises(SourceError) as error:
        toolset.find_data(accession="P1")
    assert str(error.value) == f"{first[:200]}\n{second[:200]}"
    found = core.FindResult("structure", searched=["rcsb"], notes=[note], message="Nothing found for P1 in rcsb.")
    monkeypatch.setattr(core, "find", lambda **arguments: found)
    with pytest.raises(UsageError) as error:
        toolset.find_data(accession="P1")
    assert str(error.value) == f"{note[:200]}\nNothing found for P1 in rcsb."
    found.message = ""
    assert toolset.find_data(accession="P1")["notes"] == [note[:200]]


def blast_folder(tmp_path, monkeypatch):
    from test_blast import DATA

    folder = tmp_path / "data"
    target = folder / "protein" / "test" / "proteins.fasta.gz"
    target.parent.mkdir(parents=True)
    target.write_bytes(gzip.compress((DATA / "proteins.fasta").read_bytes()))
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(folder))
    return folder, target


def test_blast_local_finds_the_protein(tmp_path, monkeypatch):
    from test_blast import PROTEINS

    folder, target = blast_folder(tmp_path, monkeypatch)
    result = call(build_server(sources=[]), "blast_local", {"sequence": PROTEINS["sp|P00330|ADH1_YEAST"], "database": "protein/test/proteins.fasta.gz"})
    data = json.loads(text_of(result))
    assert result.is_error is False
    assert sorted(data) == ["built", "database", "evalue", "hits", "max_hits", "program", "query", "query_id", "query_letters"]
    assert (data["query"], data["query_id"]) == ("sequence", None)
    assert (data["program"], data["database"], data["hits"][0]["subject"], data["hits"][0]["identity"]) == (
        "blastp", "protein/test/proteins.fasta.gz", "sp|P00330|ADH1_YEAST", 100.0
    )
    again = call(build_server(sources=[]), "blast_local", {"sequence": PROTEINS["sp|P00330|ADH1_YEAST"], "database": str(target), "max_hits": 1})
    data = json.loads(text_of(again))
    assert (data["built"], len(data["hits"]), data["database"]) == (False, 1, "protein/test/proteins.fasta.gz")


@pytest.mark.parametrize(
    "database,message",
    [
        ("../outside.fa", "Refused: ../outside.fa is a path outside the data folder."),
        ("/etc/passwd", "Refused: /etc/passwd is a path outside the data folder."),
        ("link.fa", "Refused: link.fa is a path outside the data folder."),
        ("-remote", "No such FASTA file: -remote."),
        ("", "Give the database: a FASTA file below the data folder."),
    ],
)
def test_blast_local_refuses_paths_outside_the_data_folder(tmp_path, monkeypatch, database, message):
    folder, _ = blast_folder(tmp_path, monkeypatch)
    outside = tmp_path / "outside.fa"
    outside.write_text(">x\nMSIPETQKGV\n")
    (folder / "link.fa").symlink_to(outside)
    result = call(build_server(sources=[]), "blast_local", {"sequence": "MSIPETQKGV", "database": database})
    assert (result.is_error, text_of(result)) == (True, message)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["data", "outside.fa"]


@pytest.mark.parametrize(
    "arguments,message",
    [
        ({"sequence": "A" * 100_001}, "The query has 100,001 letters. The most is 100,000."),
        ({"sequence": "MSIPET -outfmt 0"}, "The query may hold only sequence letters, not '-'."),
        ({"sequence": "MSIPET", "max_hits": 1000}, "max_hits must be a whole number from 1 to 100."),
    ],
)
def test_blast_local_refuses_bad_arguments(tmp_path, monkeypatch, arguments, message):
    blast_folder(tmp_path, monkeypatch)
    result = call(build_server(sources=[]), "blast_local", {"database": "protein/test/proteins.fasta.gz", **arguments})
    assert (result.is_error, text_of(result)) == (True, message)


def test_blast_local_has_the_time_limit_of_the_setting(tmp_path, monkeypatch):
    from biodbcore import blast

    blast_folder(tmp_path, monkeypatch)
    limits = []
    monkeypatch.setattr(blast, "_run_search", lambda *args: limits.append(args[-1]) or [])
    monkeypatch.setenv("BIODBCORE_BLAST_TIMEOUT", "42")
    result = call(build_server(sources=[]), "blast_local", {"database": "protein/test/proteins.fasta.gz", "sequence": "MSIPETQKGV"})
    assert (result.is_error, limits) == (False, [42])


def write_query(folder, name="protein/P00330/P00330.fasta.gz", packed=True):
    from test_blast import PROTEINS

    letters = PROTEINS["sp|P00330|ADH1_YEAST"]
    text = ">sp|P00330|ADH1_YEAST Alcohol dehydrogenase 1 OS=Saccharomyces cerevisiae\n"
    text += "".join(letters[i : i + 60] + "\n" for i in range(0, len(letters), 60))
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(text.encode()) if packed else text.encode())
    return path, len(letters)


@pytest.mark.parametrize("packed", [True, False])
def test_blast_local_reads_the_query_from_a_file(tmp_path, monkeypatch, packed):
    folder, _ = blast_folder(tmp_path, monkeypatch)
    path, letters = write_query(folder, packed=packed)
    for query in ("protein/P00330/P00330.fasta.gz", str(path)):
        result = call(build_server(sources=[]), "blast_local", {"query": query, "database": "protein/test/proteins.fasta.gz", "max_hits": 1})
        data = json.loads(text_of(result))
        assert result.is_error is False
        assert (data["query"], data["query_id"], data["query_letters"]) == ("protein/P00330/P00330.fasta.gz", "sp|P00330|ADH1_YEAST", letters)
        assert (data["hits"][0]["subject"], data["hits"][0]["identity"]) == ("sp|P00330|ADH1_YEAST", 100.0)


@pytest.mark.parametrize(
    "arguments,message",
    [
        ({"query": "../outside.fa"}, "Refused: ../outside.fa is a path outside the data folder."),
        ({"query": "/etc/passwd"}, "Refused: /etc/passwd is a path outside the data folder."),
        ({"query": "link.fa"}, "Refused: link.fa is a path outside the data folder."),
        ({"query": "-remote"}, "No such query file: -remote."),
        ({"query": "protein"}, "The query protein is not a regular file."),
        ({"query": "protein/test/proteins.fasta.gz"}, "The query must be one sequence. It has 6."),
        ({"query": "protein/P00330/P00330.fasta.gz", "sequence": "MSIPET"}, "Give exactly one of query (a FASTA file below the data folder) and sequence."),
        ({}, "Give exactly one of query (a FASTA file below the data folder) and sequence."),
        ({"query": ""}, "Give exactly one of query (a FASTA file below the data folder) and sequence."),
    ],
)
def test_blast_local_refuses_bad_query_files(tmp_path, monkeypatch, arguments, message):
    folder, _ = blast_folder(tmp_path, monkeypatch)
    write_query(folder)
    outside = tmp_path / "outside.fa"
    outside.write_text(">x\nMSIPETQKGV\n")
    (folder / "link.fa").symlink_to(outside)
    result = call(build_server(sources=[]), "blast_local", {"database": "protein/test/proteins.fasta.gz", **arguments})
    assert (result.is_error, text_of(result)) == (True, message)


def test_blast_local_refuses_a_very_large_query_file(tmp_path, monkeypatch):
    folder, _ = blast_folder(tmp_path, monkeypatch)
    (folder / "big.fa").write_text(">big\n" + ("A" * 60 + "\n") * 20_000)
    result = call(build_server(sources=[]), "blast_local", {"query": "big.fa", "database": "protein/test/proteins.fasta.gz"})
    assert (result.is_error, text_of(result)) == (True, "The query file big.fa is above 1 MB. It must hold one sequence of at most 100,000 letters.")


def test_blast_local_description_says_not_to_type_a_sequence_from_memory():
    assert "Never write a sequence from memory" in toolset.BLAST_DESCRIPTION
    assert "query" in toolset.BLAST_DESCRIPTION
    assert "only for letters that the user gave" in toolset.ARGUMENTS["sequence"]


def test_blast_local_without_blast_is_a_tool_error(tmp_path, monkeypatch):
    blast_folder(tmp_path, monkeypatch)
    monkeypatch.setenv("PATH", str(tmp_path))
    result = call(build_server(sources=[]), "blast_local", {"sequence": "MSIPET", "database": "protein/test/proteins.fasta.gz"})
    assert (result.is_error, text_of(result)) == (True, "BLAST+ is not installed. Install it with: conda install -c bioconda blast")


def test_blast_local_with_a_broken_file_is_a_readable_tool_error(tmp_path, monkeypatch):
    from test_blast import PROTEINS

    _, target = blast_folder(tmp_path, monkeypatch)
    monkeypatch.setattr(blast, "TYPE_SAMPLE", 50)
    whole = target.read_bytes()
    target.write_bytes(whole[: len(whole) // 2])
    result = call(build_server(sources=[]), "blast_local", {"sequence": PROTEINS["sp|P00330|ADH1_YEAST"], "database": "protein/test/proteins.fasta.gz"})
    assert result.is_error is True
    assert text_of(result).startswith("Cannot read proteins.fasta.gz: ")


def test_long_source_error_of_a_fetch_is_cut(monkeypatch, tmp_path):
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))
    first, second = "uniprot: " + "x" * 1200, "second line " + "y" * 400

    def failing(*arguments, **keywords):
        raise SourceError(f"{first}\n{second}")

    monkeypatch.setattr(core, "fetch", failing)
    with pytest.raises(SourceError) as error:
        toolset.fetch_data("uniprot:P00330")
    assert str(error.value) == f"{first[:200]}\n{second[:200]}"


def test_fetch_gives_an_absolute_path_that_blast_local_accepts(tmp_path, monkeypatch, server):
    from test_blast import PROTEINS

    blast_folder(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BIODBCORE_DATA_DIR", "data")
    serve_erz(server)
    result = call(local_server(server), "fetch_data", {"item": "ena-variants:ERZ290008"})
    path = json.loads(text_of(result))["files"][0]["path"]
    assert path == str(tmp_path / "data" / "variants" / "ERZ290008" / "WA_RM_2_T4.de_novo.vcf.gz")
    nested = tmp_path / "data" / "data" / "protein" / "test" / "proteins.fasta.gz"
    nested.parent.mkdir(parents=True)
    nested.write_text(">sp|Q99999|OTHER_TEST Other\nMKVLAAGIVALLLAAGCSS\n")
    data = toolset.blast_local(PROTEINS["sp|P00330|ADH1_YEAST"], "data/protein/test/proteins.fasta.gz", max_hits=1)
    assert (data["database"], data["hits"]) == ("data/protein/test/proteins.fasta.gz", [])


@pytest.mark.parametrize("length", [300, 250])
def test_blast_local_with_a_very_long_name_is_a_tool_error(tmp_path, monkeypatch, length):
    folder, _ = blast_folder(tmp_path, monkeypatch)
    name = "x" * (length - 3) + ".fa"
    if length < 255:
        (folder / name).write_text(">x\nMSIPETQKGV\n")
    result = call(build_server(sources=[]), "blast_local", {"sequence": "MSIPETQKGV", "database": name})
    assert result.is_error is True
    assert "Error executing tool" not in text_of(result)



def test_blast_local_refuses_a_database_folder_that_is_a_link(tmp_path, monkeypatch):
    _, target = blast_folder(tmp_path, monkeypatch)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    target.with_name(target.name + ".blastdb").symlink_to(elsewhere, target_is_directory=True)
    result = call(build_server(sources=[]), "blast_local", {"sequence": "MSIPET", "database": "protein/test/proteins.fasta.gz"})
    assert (result.is_error, text_of(result)) == (True, "proteins.fasta.gz.blastdb is a link. Remove it, and the next search builds the database again.")
    assert list(elsewhere.iterdir()) == []
