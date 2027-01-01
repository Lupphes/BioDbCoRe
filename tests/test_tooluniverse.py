import json
from importlib.resources import files

import pytest

from biodbcore import registry, toolset
from biodbcore.sources.ena_variants import EnaVariants
from proteins import protein_sources, serve_proteins
from test_server import RECORD_KEYS, serve_erz

NAMES = ["BioDbCoRe_blast_local", "BioDbCoRe_fetch_data", "BioDbCoRe_find_data", "BioDbCoRe_list_sources"]


def configs():
    return {c["name"]: c for c in json.loads(files("biodbcore.tooluniverse").joinpath("data/biodbcore_tools.json").read_text())}


def test_configs_have_the_mcp_descriptions_and_arguments():
    pytest.importorskip("mcp")
    import anyio
    from mcp import Client

    from biodbcore.server import build_server

    async def go():
        async with Client(build_server(sources=[])) as client:
            return (await client.list_tools()).tools

    mcp_tools = {tool.name: tool for tool in anyio.run(go)}
    found = configs()
    assert sorted(found) == NAMES
    for name, config in found.items():
        tool = mcp_tools[name.removeprefix("BioDbCoRe_")]
        assert config["description"] == tool.description
        assert sorted(config["parameter"]["properties"]) == sorted(tool.input_schema["properties"])
        assert sorted(config["parameter"].get("required", [])) == sorted(tool.input_schema.get("required", []))
    assert found["BioDbCoRe_find_data"]["description"] == toolset.FIND_DESCRIPTION


@pytest.fixture
def universe(server, monkeypatch):
    pytest.importorskip("tooluniverse")
    from tooluniverse import ToolUniverse

    monkeypatch.setattr(registry, "sources", lambda: {"ena-variants": EnaVariants(portal=f"{server.url}/ena")})
    tu = ToolUniverse()
    tu.load_tools()
    return tu


def run(tu, name, **arguments):
    return tu.run_one_function({"name": name, "arguments": arguments})


def test_tools_load_from_the_entry_point(universe):
    loaded = [name for name in universe.all_tool_dict if name.startswith("BioDbCoRe_")]
    assert sorted(loaded) == NAMES


def test_find_data(universe, server):
    serve_erz(server)
    result = run(universe, "BioDbCoRe_find_data", accession="ERZ290008")
    assert result["status"] == "success"
    assert [item["id"] for item in result["data"]["items"]] == ["ena-variants:ERZ290008"]


def test_fetch_data_returns_paths_and_records_not_content(universe, server, tmp_path, monkeypatch):
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))
    serve_erz(server)
    result = run(universe, "BioDbCoRe_fetch_data", item="ena-variants:ERZ290008")
    assert result["status"] == "success"
    vcf = tmp_path / "variants" / "ERZ290008" / "WA_RM_2_T4.de_novo.vcf.gz"
    assert [f["path"] for f in result["data"]["files"]] == [str(vcf), str(vcf) + ".tbi"]
    assert vcf.exists()
    text = json.dumps(result)
    assert "chrI" not in text and "fileformat" not in text
    assert sorted(result["data"]) == ["files", "item"]
    assert [sorted(f) for f in result["data"]["files"]] == [["path", "record", "status"]] * 2
    assert [set(f["record"]) for f in result["data"]["files"]] == [RECORD_KEYS] * 2
    assert [f["record"]["query"] for f in result["data"]["files"]] == [{"item": "ena-variants:ERZ290008"}] * 2


def test_size_limit_is_an_error_result(universe, server, tmp_path, monkeypatch):
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))
    serve_erz(server, vcf=b"v" * 3539)
    result = run(universe, "BioDbCoRe_fetch_data", item="ena-variants:ERZ290008", max_bytes="1kB")
    assert result == {"error": "Refused: ERZ290008 has 2 files, 3.6 kB in total. The limit is 1 kB.\nOnly the user can raise the limit, with the setting BIODBCORE_MAX_BYTES."}
    assert not any(tmp_path.iterdir())


def test_max_bytes_cannot_raise_the_setting(universe, server, tmp_path, monkeypatch):
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BIODBCORE_MAX_BYTES", "1kB")
    serve_erz(server, vcf=b"v" * 3539)
    result = run(universe, "BioDbCoRe_fetch_data", item="ena-variants:ERZ290008", max_bytes="1GB")
    assert result == {"error": "Refused: ERZ290008 has 2 files, 3.6 kB in total. The limit is 1 kB.\nOnly the user can raise the limit, with the setting BIODBCORE_MAX_BYTES."}
    assert not any(tmp_path.iterdir())


def test_subfolder_outside_the_data_folder_is_an_error_result(universe, server, tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(data_dir))
    serve_erz(server)
    result = run(universe, "BioDbCoRe_fetch_data", item="ena-variants:ERZ290008", subfolder="../outside")
    assert result == {"error": "Refused: ../outside is a path outside the data folder."}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["data"] and not any(data_dir.iterdir())
    assert server.requests == []


def test_list_sources(universe):
    result = run(universe, "BioDbCoRe_list_sources")
    assert result == {"status": "success", "data": {"sources": [{"name": "ena-variants", "kind": "variants"}], "tools": ["blast-local"]}}


def test_arguments_outside_the_schema_are_not_passed_on(universe, server):
    pytest.importorskip("tooluniverse")
    from biodbcore.tooluniverse.tools import BioDbCoReFindData

    tool = BioDbCoReFindData(configs()["BioDbCoRe_find_data"])
    serve_erz(server)
    result = tool.run({"accession": "ERZ290008", "sources": "nope", "organism": None})
    assert result["status"] == "success"


def test_configs_have_the_argument_descriptions():
    for config in configs().values():
        for name, schema in config["parameter"]["properties"].items():
            assert schema["description"] == toolset.ARGUMENTS[name], (config["name"], name)


def test_calls_share_one_http_client(universe, monkeypatch):
    from biodbcore.http import Client
    from biodbcore.tooluniverse.tools import BioDbCoReFetchData, BioDbCoReFindData

    seen = []
    record = staticmethod(lambda **arguments: seen.append(arguments["client"]) or {})
    monkeypatch.setattr(BioDbCoReFindData, "function", record)
    monkeypatch.setattr(BioDbCoReFetchData, "function", record)
    BioDbCoReFindData(configs()["BioDbCoRe_find_data"]).run({"accession": "ERZ290008"})
    BioDbCoReFetchData(configs()["BioDbCoRe_fetch_data"]).run({"item": "ena-variants:ERZ290008"})
    assert isinstance(seen[0], Client) and seen[0] is seen[1]


def test_unknown_read_filter_is_an_error_result(universe):
    result = run(universe, "BioDbCoRe_find_data", kind="reads", taxonomy_id=4932, filters={"platform": "ILLUMINA"})
    assert result["error"].startswith("Unknown read filter: platform. Valid names: ")


def test_unwritable_data_folder_gives_the_cli_text(universe, server, tmp_path, monkeypatch):
    blocker = tmp_path / "afile"
    blocker.write_text("")
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(blocker / "sub"))
    serve_erz(server)
    result = run(universe, "BioDbCoRe_fetch_data", item="ena-variants:ERZ290008")
    assert result == {"error": f"Cannot write {blocker / 'sub' / 'variants' / 'ERZ290008'}: Not a directory."}


@pytest.fixture
def protein_universe(server, monkeypatch):
    pytest.importorskip("tooluniverse")
    from tooluniverse import ToolUniverse

    monkeypatch.setattr(registry, "sources", lambda: {s.name: s for s in protein_sources(server)})
    tu = ToolUniverse()
    tu.load_tools()
    return tu


def test_find_and_fetch_protein_and_structure(protein_universe, server, tmp_path, monkeypatch):
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))
    serve_proteins(server)
    found = run(protein_universe, "BioDbCoRe_find_data", accession="P00330")
    assert found["status"] == "success"
    assert [i["id"] for i in found["data"]["items"]][:3] == ["uniprot:P00330", "alphafold:AF-P00330-F1", "rcsb:7NTM"]
    for item in ("uniprot:P00330", "alphafold:AF-P00330-F1", "rcsb:4W6Z"):
        result = run(protein_universe, "BioDbCoRe_fetch_data", item=item)
        assert result["status"] == "success"
        (outcome,) = result["data"]["files"]
        assert (outcome["record"]["check"], outcome["record"]["checksum"]) == ("gzip", "none from source")


def test_unknown_protein_accession_is_an_error_result(protein_universe, server):
    serve_proteins(server)
    result = run(protein_universe, "BioDbCoRe_find_data", accession="A0A000ZZZ9")
    assert result == {"error": "Nothing found for A0A000ZZZ9 in uniprot, alphafold, rcsb."}


def test_blast_local(universe, tmp_path, monkeypatch):
    from test_blast import PROTEINS
    from test_server import blast_folder

    blast_folder(tmp_path, monkeypatch)
    result = run(universe, "BioDbCoRe_blast_local", sequence=PROTEINS["sp|P00330|ADH1_YEAST"], database="protein/test/proteins.fasta.gz", max_hits=2)
    assert result["status"] == "success"
    assert (result["data"]["program"], [h["subject"] for h in result["data"]["hits"]][:1]) == ("blastp", ["sp|P00330|ADH1_YEAST"])
    assert len(result["data"]["hits"]) <= 2
    refused = run(universe, "BioDbCoRe_blast_local", sequence="MSIPET", database="../outside.fa")
    assert refused == {"error": "Refused: ../outside.fa is a path outside the data folder."}
    long = run(universe, "BioDbCoRe_blast_local", sequence="A" * 100_001, database="protein/test/proteins.fasta.gz")
    assert long == {"error": "The query has 100,001 letters. The most is 100,000."}


def test_blast_local_with_a_query_file(universe, tmp_path, monkeypatch):
    from test_server import blast_folder, write_query

    folder, _ = blast_folder(tmp_path, monkeypatch)
    write_query(folder)
    result = run(universe, "BioDbCoRe_blast_local", query="protein/P00330/P00330.fasta.gz", database="protein/test/proteins.fasta.gz", max_hits=1)
    assert result["status"] == "success"
    assert (result["data"]["query"], result["data"]["query_id"], result["data"]["hits"][0]["identity"]) == (
        "protein/P00330/P00330.fasta.gz", "sp|P00330|ADH1_YEAST", 100.0
    )
    refused = run(universe, "BioDbCoRe_blast_local", query="/etc/passwd", database="protein/test/proteins.fasta.gz")
    assert refused == {"error": "Refused: /etc/passwd is a path outside the data folder."}
