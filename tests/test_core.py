import hashlib
import os
from pathlib import Path

import pytest

from biodbcore import core
from biodbcore.errors import FetchError, SourceError, UsageError
from biodbcore.http import Client
from biodbcore.model import Item, Kind, Organism, RemoteFile, SourceAnswer
from biodbcore.organism import AmbiguousOrganism

BODY = os.urandom(10_000)
MD5 = hashlib.md5(BODY).hexdigest()
CLIENT = Client(rates={"127.0.0.1": 1000.0})


class Resolver:
    names = {"Escherichia coli": Organism(562, "Escherichia coli"), "Saccharomyces cerevisiae": Organism(4932, "Saccharomyces cerevisiae")}

    def resolve(self, client, organism=None, taxonomy_id=None):
        if organism == "Morus":
            raise AmbiguousOrganism("Morus", [Organism(3497, "Morus", "GENUS"), Organism(37577, "Morus", "GENUS")])
        for found in self.names.values():
            if found.name == organism or found.taxonomy_id == taxonomy_id:
                return found
        raise UsageError(f"Unknown organism: {organism or taxonomy_id}.")


class Stub:
    def __init__(self, name, kind, items=(), error=None, prefix="X"):
        self.name, self.kind, self._items, self.error, self.prefix = name, kind, list(items), error, prefix
        self.queries = []

    def accepts(self, accession):
        return accession.startswith(self.prefix)

    def find(self, query, client, limit):
        self.queries.append(query)
        if self.error:
            raise self.error
        items = [i for i in self._items if not query.accession or i.accession == query.accession]
        return SourceAnswer(items[:limit], len(items))


def item(source, accession, kind=Kind.GENOME, files=None):
    files = files or (RemoteFile("http://127.0.0.1:9/x", f"{accession}.fa.gz", 10, MD5, "fa.gz"),)
    return Item(source, accession, kind, "t", tuple(files))


def find(*sources, **kwargs):
    return core.find(client=CLIENT, sources=list(sources), resolver=Resolver(), **kwargs)


def test_find_by_name_names_the_taxonomy_id():
    source = Stub("g", Kind.GENOME, [item("g", "X1")])
    result = find(source, kind="genome", organism="Saccharomyces cerevisiae")
    assert result.organism.taxonomy_id == 4932
    assert source.queries[0].organism.taxonomy_id == 4932
    assert result.to_dict()["organism"] == {"taxonomy_id": 4932, "name": "Saccharomyces cerevisiae", "rank": None}


def test_nothing_found_message():
    result = find(Stub("ena-variants", Kind.VARIANTS), kind="variants", organism="Escherichia coli")
    assert result.items == [] and result.total == 0
    assert result.message == "No variants found for Escherichia coli (562) in ena-variants."


def test_several_taxa_give_candidates_and_no_items():
    result = find(Stub("g", Kind.GENOME, [item("g", "X1")]), kind="genome", organism="Morus")
    assert result.items == []
    assert [c.taxonomy_id for c in result.candidates] == [3497, 37577]


def test_unknown_organism():
    with pytest.raises(UsageError, match="Unknown organism"):
        find(Stub("g", Kind.GENOME), kind="genome", organism="Nothing")


def test_failed_source_gives_warning_and_other_items():
    good = Stub("b-good", Kind.GENOME, [item("b-good", "X1")])
    bad = Stub("a-bad", Kind.GENOME, error=SourceError("www.example.org did not answer after 4 tries: ReadTimeout."))
    result = find(bad, good, kind="genome", taxonomy_id=4932)
    assert [i.id for i in result.items] == ["b-good:X1"]
    assert result.warnings == ["a-bad failed: www.example.org did not answer after 4 tries: ReadTimeout."]


def test_every_source_failing_is_an_error_not_nothing_found():
    bad = Stub("a-bad", Kind.GENOME, error=SourceError("www.example.org answered HTTP 503 after 4 tries."))
    worse = Stub("b-bad", Kind.GENOME, error=SourceError("www.example.net did not answer after 4 tries: ReadTimeout."))
    with pytest.raises(SourceError) as error:
        find(bad, worse, kind="genome", taxonomy_id=4932)
    assert str(error.value) == (
        "a-bad failed: www.example.org answered HTTP 503 after 4 tries.\n"
        "b-bad failed: www.example.net did not answer after 4 tries: ReadTimeout."
    )


def test_max_results_total_and_stable_order():
    one = Stub("b", Kind.GENOME, [item("b", f"X{n}") for n in range(5)])
    two = Stub("a", Kind.GENOME, [item("a", f"X{n}") for n in range(5)])
    first = find(one, two, kind="genome", taxonomy_id=4932, max_results=3)
    second = find(two, one, kind="genome", taxonomy_id=4932, max_results=3)
    assert [i.id for i in first.items] == ["a:X0", "a:X1", "a:X2"]
    assert [i.id for i in first.items] == [i.id for i in second.items]
    assert first.total == 10


def test_kind_without_source():
    with pytest.raises(UsageError, match="No installed source serves the kind reads"):
        find(Stub("g", Kind.GENOME), kind="reads", taxonomy_id=4932)


def test_one_of_organism_taxonomy_id_or_accession():
    with pytest.raises(UsageError, match="one of"):
        find(Stub("g", Kind.GENOME), kind="genome")
    with pytest.raises(UsageError, match="one of"):
        find(Stub("g", Kind.GENOME), kind="genome", organism="x", taxonomy_id=1)


def test_accession_routes_to_its_source():
    genomes = Stub("g", Kind.GENOME, [item("g", "GX1")], prefix="G")
    runs = Stub("r", Kind.READS, [item("r", "RX1", Kind.READS)], prefix="R")
    result = find(genomes, runs, accession="RX1")
    assert [i.id for i in result.items] == ["r:RX1"]
    assert genomes.queries == []


def test_accession_asks_every_source_that_accepts_it():
    proteins = Stub("uniprot", Kind.PROTEIN, [item("uniprot", "P1", Kind.PROTEIN)], prefix="P")
    models = Stub("alphafold", Kind.STRUCTURE, [item("alphafold", "P1", Kind.STRUCTURE)], prefix="P")
    entries = Stub("rcsb", Kind.STRUCTURE, [item("rcsb", "P1", Kind.STRUCTURE)], prefix="P")
    result = find(entries, models, proteins, accession="P1")
    assert [i.id for i in result.items] == ["uniprot:P1", "alphafold:P1", "rcsb:P1"]
    assert (result.kind, result.searched, result.total) == (None, ["uniprot", "alphafold", "rcsb"], 3)
    structures = find(entries, models, proteins, accession="P1", kind="structure")
    assert [i.id for i in structures.items] == ["alphafold:P1", "rcsb:P1"]
    assert structures.kind == "structure" and len(proteins.queries) == 1


def test_accession_of_another_kind_names_the_kinds():
    proteins = Stub("uniprot", Kind.PROTEIN, prefix="P")
    models = Stub("alphafold", Kind.STRUCTURE, prefix="P")
    with pytest.raises(UsageError) as error:
        find(proteins, models, accession="P1", kind="genome")
    assert str(error.value) == "P1 is protein or structure data, not genome."


def test_accession_keeps_the_answers_when_one_source_fails():
    proteins = Stub("uniprot", Kind.PROTEIN, [item("uniprot", "P1", Kind.PROTEIN)], prefix="P")
    entries = Stub("rcsb", Kind.STRUCTURE, prefix="P", error=SourceError("rcsb is down"))
    result = find(proteins, entries, accession="P1")
    assert [i.id for i in result.items] == ["uniprot:P1"]
    assert result.warnings == ["rcsb failed: rcsb is down"]
    with pytest.raises(SourceError, match="rcsb failed: rcsb is down"):
        find(entries, accession="P1")


def test_accession_without_items_in_several_sources():
    result = find(Stub("uniprot", Kind.PROTEIN, prefix="P"), Stub("rcsb", Kind.STRUCTURE, prefix="P"), accession="P404")
    assert result.message == "Nothing found for P404 in uniprot, rcsb."


def test_accession_of_a_plugin_kind_comes_after_the_built_in_kinds():
    plugin = Stub("a-plugin", "expression", [item("a-plugin", "P1", "expression")], prefix="P")
    proteins = Stub("uniprot", Kind.PROTEIN, [item("uniprot", "P1", Kind.PROTEIN)], prefix="P")
    result = find(plugin, proteins, accession="P1")
    assert [i.id for i in result.items] == ["uniprot:P1", "a-plugin:P1"]


def test_unknown_accession():
    with pytest.raises(UsageError, match="Unknown accession: Q1"):
        find(Stub("g", Kind.GENOME), accession="Q1")


def test_known_accession_without_item():
    result = find(Stub("g", Kind.GENOME), accession="X404")
    assert result.message == "Nothing found for X404 in g."


def test_fetch_layout_and_records(server, tmp_path):
    url = server.add("/x.fa.gz", BODY)
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile(url, "x.fa.gz", len(BODY), MD5, "fa.gz")])])
    result = core.fetch("g:X1", outdir=tmp_path, client=CLIENT, sources=[source])
    path = tmp_path / "genome" / "X1" / "x.fa.gz"
    assert result.files[0].path == path and path.read_bytes() == BODY
    assert result.files[0].record["check"] == "md5"
    assert result.files[0].record["query"] == {"item": "g:X1"}


def test_fetch_uses_data_dir_setting(server, tmp_path, monkeypatch):
    url = server.add("/x.fa.gz", BODY)
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile(url, "x.fa.gz", len(BODY), MD5, "fa.gz")])])
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))
    core.fetch("g:X1", client=CLIENT, sources=[source])
    assert (tmp_path / "genome" / "X1" / "x.fa.gz").exists()



def test_fetch_reports_progress_over_all_files_of_the_item(server, tmp_path):
    second = os.urandom(3_000)
    files = [
        RemoteFile(server.add("/x.fa.gz", BODY), "x.fa.gz", len(BODY), MD5, "fa.gz"),
        RemoteFile(server.add("/y.fa.gz", second), "y.fa.gz", len(second), hashlib.md5(second).hexdigest(), "fa.gz"),
    ]
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=files)])
    calls = []
    core.fetch("g:X1", outdir=tmp_path, client=CLIENT, sources=[source], progress=lambda *a: calls.append(a))
    whole = len(BODY) + len(second)
    assert {total for _, _, total in calls} == {whole}
    assert calls[-1] == ("y.fa.gz", whole, whole)
    assert ("x.fa.gz", len(BODY), whole) in calls
    assert [done for _, done, _ in calls] == sorted(done for _, done, _ in calls)


def test_fetch_into_a_subfolder(server, tmp_path):
    url = server.add("/x.fa.gz", BODY)
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile(url, "x.fa.gz", len(BODY), MD5, "fa.gz")])])
    core.fetch("g:X1", outdir=tmp_path, subfolder="yeast", client=CLIENT, sources=[source])
    assert (tmp_path / "yeast" / "genome" / "X1" / "x.fa.gz").read_bytes() == BODY


@pytest.mark.parametrize("subfolder", ["../outside", "/etc", "a/../../outside"])
def test_subfolder_outside_the_data_folder_is_refused(server, tmp_path, subfolder):
    data = tmp_path / "data"
    data.mkdir()
    source = Stub("g", Kind.GENOME, [item("g", "X1")])
    with pytest.raises(UsageError, match=f"^Refused: {subfolder} is a path outside the data folder.$"):
        core.fetch("g:X1", outdir=data, subfolder=subfolder, client=CLIENT, sources=[source])
    assert sorted(p.name for p in tmp_path.iterdir()) == ["data"] and not any(data.iterdir())
    assert source.queries == [] and server.requests == []

def test_fetch_without_data_folder(monkeypatch):
    monkeypatch.delenv("BIODBCORE_DATA_DIR", raising=False)
    with pytest.raises(UsageError, match="No data folder. Add --outdir or set BIODBCORE_DATA_DIR."):
        core.fetch("g:X1", client=CLIENT, sources=[Stub("g", Kind.GENOME)])


def test_size_limit_refuses_before_download(server, tmp_path):
    url = server.add("/x.fastq.gz", BODY)
    files = [RemoteFile(url, "r_1.fastq.gz", 20_600_000_000, MD5, "fastq.gz"), RemoteFile(url, "r_2.fastq.gz", 20_600_000_000, MD5, "fastq.gz")]
    source = Stub("ena-reads", Kind.READS, [item("ena-reads", "XRR1", Kind.READS, files)])
    with pytest.raises(UsageError) as error:
        core.fetch("ena-reads:XRR1", outdir=tmp_path, client=CLIENT, sources=[source])
    assert str(error.value) == (
        "Refused: XRR1 has 2 files, 41.2 GB in total. The limit is 2 GB.\nTo fetch it, add --max_bytes 42GB."
    )
    assert server.requests == []
    assert not (tmp_path / "reads").exists()


def test_size_limit_message_for_one_file(server, tmp_path):
    url = server.add("/x.fa.gz", BODY)
    files = [RemoteFile(url, "x.fa.gz", 3_843_460, MD5, "fasta.gz")]
    source = Stub("g", Kind.GENOME, [item("g", "X1", Kind.GENOME, files)])
    with pytest.raises(UsageError, match=r"^Refused: X1 has 1 file, 3.8 MB in total. The limit is 1 MB."):
        core.fetch("g:X1", outdir=tmp_path, max_bytes=1_000_000, client=CLIENT, sources=[source])


def test_size_limit_setting(server, tmp_path, monkeypatch):
    url = server.add("/x.fa.gz", BODY)
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile(url, "x.fa.gz", len(BODY), MD5, "fa.gz")])])
    monkeypatch.setenv("BIODBCORE_MAX_BYTES", "5kB")
    with pytest.raises(UsageError, match="The limit is 5 kB"):
        core.fetch("g:X1", outdir=tmp_path, client=CLIENT, sources=[source])
    core.fetch("g:X1", outdir=tmp_path, max_bytes="20kB", client=CLIENT, sources=[source])


def test_unknown_size_stops_during_download(server, tmp_path):
    url = server.add("/x.fa.gz", BODY)
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile(url, "x.fa.gz", None, None, "fa.gz")])])
    with pytest.raises(FetchError, match="size limit"):
        core.fetch("g:X1", outdir=tmp_path, max_bytes=5000, client=CLIENT, sources=[source])


def test_present_files_do_not_count_against_the_limit(server, tmp_path):
    url = server.add("/x.fa.gz", BODY)
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile(url, "x.fa.gz", len(BODY), MD5, "fa.gz")])])
    core.fetch("g:X1", outdir=tmp_path, client=CLIENT, sources=[source])
    again = core.fetch("g:X1", outdir=tmp_path, max_bytes=1, client=CLIENT, sources=[source])
    assert again.files[0].status == "present"



@pytest.mark.parametrize("with_source_md5", [True, False])
def test_damaged_present_file_counts_against_the_limit(server, tmp_path, with_source_md5):
    url = server.add("/x.fa", BODY)
    files = [RemoteFile(url, "x.fa", len(BODY), MD5 if with_source_md5 else None, "fa")]
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=files)])
    first = core.fetch("g:X1", outdir=tmp_path, client=CLIENT, sources=[source])
    final = first.files[0].path
    data = bytearray(final.read_bytes())
    data[100:104] = bytes(b ^ 0xFF for b in data[100:104])
    final.write_bytes(bytes(data))
    with pytest.raises(UsageError, match=r"^Refused: X1 has 1 file"):
        core.fetch("g:X1", outdir=tmp_path, max_bytes=1, client=CLIENT, sources=[source])
    assert final.read_bytes() == bytes(data)

def test_fetch_unknown_item(tmp_path):
    with pytest.raises(UsageError, match="Unknown item: g:X9"):
        core.fetch("g:X9", outdir=tmp_path, client=CLIENT, sources=[Stub("g", Kind.GENOME)])
    with pytest.raises(UsageError, match="Unknown source: nope"):
        core.fetch("nope:X9", outdir=tmp_path, client=CLIENT, sources=[Stub("g", Kind.GENOME)])
    with pytest.raises(UsageError, match="source:accession"):
        core.fetch("X9", outdir=tmp_path, client=CLIENT, sources=[Stub("g", Kind.GENOME)])


@pytest.mark.parametrize("text,value", [("2GB", 2 * 10**9), ("500 MB", 500 * 10**6), ("1234", 1234), ("1.5GB", 1_500_000_000)])
def test_parse_size(text, value):
    assert core.parse_size(text) == value


def test_parse_size_refuses_nonsense():
    with pytest.raises(UsageError, match="Invalid size"):
        core.parse_size("lots")


def test_unknown_size_file_gets_only_the_room_the_known_files_leave(server, tmp_path):
    unknown = server.add("/u.vcf.gz", b"u" * 8)
    known = server.add("/k.vcf.gz", b"k" * 8)
    files = [RemoteFile(unknown, "u.vcf.gz", None, None, "vcf.gz"), RemoteFile(known, "k.vcf.gz", 8, None, "vcf.gz")]
    source = Stub("v", Kind.VARIANTS, [item("v", "X1", Kind.VARIANTS, files)])
    with pytest.raises(FetchError, match="passed the size limit of 2 bytes"):
        core.fetch("v:X1", outdir=tmp_path, max_bytes=10, client=CLIENT, sources=[source])


def test_item_without_files_is_an_error(tmp_path):
    empty = Item("ena-reads", "XRR1", Kind.READS, "t", ())
    source = Stub("ena-reads", Kind.READS, [empty])
    with pytest.raises(SourceError, match=r"^ena-reads gives no files for XRR1\.$"):
        core.fetch("ena-reads:XRR1", outdir=tmp_path, client=CLIENT, sources=[source])


def test_parse_size_keeps_decimal_bytes():
    assert core.parse_size("1.001kB") == 1001


def test_checked_known_file_gives_its_room_back(server, tmp_path):
    unknown = server.add("/u.vcf", b"u" * 8)
    known_body = b"k" * 8
    known = server.add("/k.vcf.gz", known_body)
    files = [
        RemoteFile(known, "k.vcf.gz", 8, hashlib.md5(known_body).hexdigest(), "vcf.gz"),
        RemoteFile(unknown, "u.vcf", None, None, "vcf"),
    ]
    source = Stub("v", Kind.VARIANTS, [item("v", "X1", Kind.VARIANTS, files)])
    (tmp_path / "variants" / "X1").mkdir(parents=True)
    (tmp_path / "variants" / "X1" / "k.vcf.gz").write_bytes(known_body)
    result = core.fetch("v:X1", outdir=tmp_path, max_bytes=10, client=CLIENT, sources=[source])
    assert [o.status for o in result.files] == ["checked", "downloaded"]


def test_unknown_read_filter_is_refused():
    with pytest.raises(UsageError) as error:
        core.find(kind="reads", taxonomy_id=4932, filters={"platform": "ILLUMINA"}, sources=[])
    assert str(error.value) == (
        "Unknown read filter: platform. Valid names: genome_size_ungapped, include_subtaxa, "
        "instrument_platform, library_strategy, maximum_coverage, minimum_coverage."
    )


@pytest.mark.parametrize(
    ("filters", "message"),
    [
        ({"minimum_coverage": "40"}, 'The read filter minimum_coverage must be a number, not "40".'),
        ({"maximum_coverage": True}, "The read filter maximum_coverage must be a number, not true."),
        ({"genome_size_ungapped": 1.5}, "The read filter genome_size_ungapped must be a whole number, not 1.5."),
        ({"instrument_platform": 454}, "The read filter instrument_platform must be text, not 454."),
        ({"include_subtaxa": "false"}, 'The read filter include_subtaxa must be true or false, not "false".'),
    ],
)
def test_read_filter_of_the_wrong_type_is_refused(filters, message):
    with pytest.raises(UsageError) as error:
        core.find(kind="reads", taxonomy_id=4932, filters=filters, sources=[])
    assert str(error.value) == message


def test_subfolder_with_a_nul_character_is_refused(tmp_path):
    with pytest.raises(UsageError) as error:
        core.fetch("g:X1", outdir=tmp_path, subfolder="a\0b", sources=[])
    assert str(error.value) == "Refused: the subfolder has a NUL character."


def test_subfolder_may_be_a_path(server, tmp_path):
    url = server.add("/x.fa.gz", BODY)
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile(url, "x.fa.gz", len(BODY), MD5, "fa.gz")])])
    result = core.fetch("g:X1", outdir=tmp_path, subfolder=Path("yeast"), client=CLIENT, sources=[source])
    assert result.files[0].path == tmp_path.resolve() / "yeast" / "genome" / "X1" / "x.fa.gz"


FIXED_HINT = "Only the user can raise the limit, with the setting BIODBCORE_MAX_BYTES."


@pytest.mark.parametrize(("setting", "asked", "limit"), [(None, "5GB", "2 GB"), ("5kB", "1GB", "5 kB"), ("1GB", "5kB", "5 kB")])
def test_fixed_limit_is_the_lower_of_the_request_and_the_setting(server, tmp_path, monkeypatch, setting, asked, limit):
    url = server.add("/x.fa.gz", BODY)
    size = 3_000_000_000 if setting is None else 6_000
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile(url, "x.fa.gz", size, MD5, "fa.gz")])])
    if setting:
        monkeypatch.setenv("BIODBCORE_MAX_BYTES", setting)
    with pytest.raises(UsageError) as error:
        core.fetch("g:X1", outdir=tmp_path, max_bytes=asked, fixed_limit=True, client=CLIENT, sources=[source])
    assert str(error.value).endswith(f"The limit is {limit}.\n{FIXED_HINT}")
    assert "--max_bytes" not in str(error.value)
    assert server.requests == []


def test_fixed_limit_holds_while_a_file_of_unknown_size_downloads(server, tmp_path, monkeypatch):
    url = server.add("/x.fa.gz", BODY)
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile(url, "x.fa.gz", None, None, "fa.gz")])])
    monkeypatch.setenv("BIODBCORE_MAX_BYTES", "5kB")
    with pytest.raises(FetchError) as error:
        core.fetch("g:X1", outdir=tmp_path, max_bytes="1GB", fixed_limit=True, client=CLIENT, sources=[source])
    assert str(error.value) == f"x.fa.gz passed the size limit of 5 kB during download. The partial file is deleted.\n{FIXED_HINT}"
    assert not list(tmp_path.rglob("*.part")) and not list(tmp_path.rglob("x.fa.gz"))


def test_cli_limit_does_not_read_the_setting(server, tmp_path, monkeypatch):
    url = server.add("/x.fa.gz", BODY)
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile(url, "x.fa.gz", len(BODY), MD5, "fa.gz")])])
    monkeypatch.setenv("BIODBCORE_MAX_BYTES", "invalid")
    assert core.fetch("g:X1", outdir=tmp_path, max_bytes="1MB", client=CLIENT, sources=[source]).files[0].status == "downloaded"


def test_cli_limit_may_be_above_the_setting(server, tmp_path, monkeypatch):
    url = server.add("/x.fa.gz", BODY)
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile(url, "x.fa.gz", len(BODY), MD5, "fa.gz")])])
    monkeypatch.setenv("BIODBCORE_MAX_BYTES", "5kB")
    assert core.fetch("g:X1", outdir=tmp_path, max_bytes="20kB", client=CLIENT, sources=[source]).files[0].status == "downloaded"


@pytest.mark.parametrize(
    "item",
    ["ncbi-genomes:../../taxonomy/taxon/4932#", 'ena-reads:SRR1" OR run_accession="DRR2', "uniprot:P00330 OR reviewed:true", "alphafold:P00330/../x"],
)
def test_fetch_refuses_an_accession_the_source_does_not_accept_before_any_request(server, tmp_path, item):
    from biodbcore import registry

    with pytest.raises(UsageError, match="is not an accession of"):
        core.fetch(item, outdir=tmp_path, client=CLIENT, sources=registry.sources())
    assert server.requests == []


@pytest.mark.parametrize("source_name", ["alphafold", "ena-reads", "ena-variants", "ncbi-genomes", "rcsb", "uniprot"])
def test_each_source_refuses_an_accession_it_does_not_accept(server, source_name):
    from biodbcore import registry
    from biodbcore.model import Query

    source = registry.sources()[source_name]
    with pytest.raises(UsageError, match="is not an accession of"):
        source.find(Query(kind=source.kind, accession="X/../Y"), CLIENT, 1)
    assert server.requests == []


class Broken(Stub):
    def __init__(self, error):
        super().__init__("broken", Kind.GENOME)
        self.raised = error

    def find(self, query, client, limit):
        raise self.raised


@pytest.mark.parametrize("error", [KeyError("tax_id"), IndexError("list"), TypeError("x"), ValueError("x"), AttributeError("x"), OverflowError("x")])
def test_an_unreadable_answer_is_a_source_error_that_names_the_source(error):
    with pytest.raises(SourceError, match=r"^broken failed: broken gave an answer that BioDbCoRe cannot read"):
        find(Broken(error), kind="genome", organism="Escherichia coli")
    with pytest.raises(SourceError, match=r"^broken gave an answer that BioDbCoRe cannot read"):
        core.resolve_item("broken:X1", [Broken(error)], CLIENT)


@pytest.mark.parametrize("value", [True, False, -5])
def test_parse_size_refuses_booleans_and_negative_numbers(value):
    with pytest.raises(UsageError, match="Invalid size"):
        core.parse_size(value)


@pytest.mark.parametrize("max_results", [True, 0, 1.5])
def test_max_results_must_be_a_whole_number(max_results):
    with pytest.raises(UsageError, match="max_results"):
        find(Stub("g", Kind.GENOME), kind="genome", organism="Escherichia coli", max_results=max_results)


@pytest.mark.parametrize("taxonomy_id", [True, 0, -3])
def test_taxonomy_id_must_be_a_positive_whole_number(taxonomy_id):
    with pytest.raises(UsageError, match="taxonomy id"):
        find(Stub("g", Kind.GENOME), kind="genome", taxonomy_id=taxonomy_id)


@pytest.mark.parametrize("name", ["..", ".", "../x.fa", "a/b.fa", "a\\b.fa", ".hidden", "a\nb", "", "x" * 201])
def test_a_file_name_that_is_not_a_safe_single_name_is_a_source_error(tmp_path, name):
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile("http://127.0.0.1:9/x", name, 10, MD5, "fa.gz")])])
    with pytest.raises(SourceError, match="which is not a safe file name"):
        core.fetch("g:X1", outdir=tmp_path, client=CLIENT, sources=[source])
    assert list(tmp_path.iterdir()) == []


def test_an_accession_the_source_does_not_accept_in_its_answer_is_a_source_error():
    source = Stub("g", Kind.GENOME, [item("g", "..")], prefix="")
    with pytest.raises(SourceError, match="which is not one of its accessions"):
        find(source, kind="genome", organism="Escherichia coli")


@pytest.mark.parametrize("size", [-1, True, "10"])
def test_a_size_that_is_not_a_number_of_bytes_is_a_source_error(size):
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile("http://127.0.0.1:9/x", "x.fa.gz", size, MD5, "fa.gz")])])
    with pytest.raises(SourceError, match="which is not a number of bytes"):
        find(source, kind="genome", organism="Escherichia coli")


@pytest.mark.parametrize(
    "url",
    ["http://ftp.ncbi.nlm.nih.gov/x.fa.gz", "https://example.org/x.fa.gz", "https://ncbi.nlm.nih.gov.example.org/x", "file:///etc/passwd", "https://user@ftp.ncbi.nlm.nih.gov/x", "https://evil.example\\.ncbi.nlm.nih.gov/x"],
)
def test_an_address_outside_the_hosts_of_the_source_is_a_source_error(url):
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile(url, "x.fa.gz", 10, MD5, "fa.gz")])])
    source.hosts = ("ncbi.nlm.nih.gov",)
    with pytest.raises(SourceError, match="which is not an https address of g"):
        find(source, kind="genome", organism="Escherichia coli")


def test_an_https_address_of_the_source_is_kept():
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile("https://ftp.ncbi.nlm.nih.gov/x.fa.gz", "x.fa.gz", 10, MD5, "fa.gz")])])
    source.hosts = ("ncbi.nlm.nih.gov",)
    assert [i.accession for i in find(source, kind="genome", organism="Escherichia coli").items] == ["X1"]


def test_a_link_the_user_made_inside_the_data_folder_stays_allowed(server, tmp_path):
    url = server.add("/x", BODY)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    data = tmp_path / "data"
    data.mkdir()
    (data / "genome").symlink_to(elsewhere)
    source = Stub("g", Kind.GENOME, [item("g", "X1", files=[RemoteFile(url, "X1.fa.gz", len(BODY), MD5, "fa.gz")])])
    core.fetch("g:X1", outdir=data, client=CLIENT, sources=[source])
    assert (elsewhere / "X1" / "X1.fa.gz").read_bytes() == BODY


@pytest.mark.parametrize("value", ["", "  "])
def test_an_empty_read_filter_is_refused(value):
    with pytest.raises(UsageError, match="The read filter instrument_platform is empty."):
        core.find(kind="reads", taxonomy_id=4932, filters={"instrument_platform": value}, sources=[])


def test_unknown_item_keeps_the_note_of_the_source():
    class Merged(Stub):
        def find(self, query, client, limit):
            return SourceAnswer([], 0, ["Q15086 is merged into P04637. Use P04637."])

    with pytest.raises(UsageError, match=r"^Unknown item: uniprot:Q15086\. Q15086 is merged into P04637\. Use P04637\.$"):
        core.resolve_item("uniprot:Q15086", [Merged("uniprot", Kind.PROTEIN, prefix="Q")], CLIENT)


def test_lower_case_accession_names_the_upper_case_form():
    with pytest.raises(UsageError, match="Accessions are upper case: X1."):
        find(Stub("g", Kind.GENOME), accession="x1")


@pytest.mark.parametrize(
    "names",
    [
        ("x.vcf", "x.vcf"),
        ("x.vcf", "X.VCF"),
    ],
)
def test_two_files_of_one_item_that_take_the_same_place_are_a_source_error(server, tmp_path, names):
    files = [RemoteFile(server.add(f"/{index}", b"abc"), name, 3, None, "vcf") for index, name in enumerate(names)]
    source = Stub("v", Kind.VARIANTS, [item("v", "X1", Kind.VARIANTS, files)])
    with pytest.raises(SourceError, match=r"^v gave the file names .* for X1, which take the same place in the data folder\.$"):
        core.fetch("v:X1", outdir=tmp_path, client=CLIENT, sources=[source])
    assert server.requests == []


def test_a_malformed_item_of_one_source_is_a_warning_and_the_other_source_answers():
    broken = Stub("b", Kind.GENOME, [Item("b", "X2", Kind.GENOME, "t", (None,))])
    result = find(broken, Stub("g", Kind.GENOME, [item("g", "X1")]), kind="genome", organism="Escherichia coli")
    assert [i.accession for i in result.items] == ["X1"]
    assert result.warnings == ["b failed: b gave an answer that BioDbCoRe cannot read (AttributeError)."]


def test_long_source_notes_in_the_unknown_item_error_are_cut():
    class Inactive(Stub):
        def find(self, query, client, limit):
            return SourceAnswer([], 0, ["Q15086 is inactive: " + "x" * 500])

    with pytest.raises(UsageError) as error:
        core.resolve_item("uniprot:Q15086", [Inactive("uniprot", Kind.PROTEIN, prefix="Q")], CLIENT)
    assert str(error.value) == "Unknown item: uniprot:Q15086. " + ("Q15086 is inactive: " + "x" * 500)[: core.TEXT_LIMIT]


def test_a_positive_total_without_usable_items_has_a_message():
    class Empty(Stub):
        def find(self, query, client, limit):
            return SourceAnswer([], 3, ["3 runs are left out: ENA lists no FASTQ files for them."])

    result = find(Empty("ena-reads", Kind.READS), kind="reads", organism="Escherichia coli")
    assert result.items == [] and result.total == 3
    assert result.message == "None of the 3 reads found for Escherichia coli (562) in ena-reads can be fetched."


@pytest.mark.parametrize("subfolder", ["a.fa.blastdb", "a.fa.blastdb/variants", "x/A.FA.BLASTDB"])
def test_a_subfolder_in_a_blast_database_folder_is_refused(server, tmp_path, subfolder):
    source = Stub("g", Kind.GENOME, [item("g", "X1")])
    with pytest.raises(UsageError, match=r"^Refused: .* is in a BLAST database folder \(\*\.blastdb\)\.$"):
        core.fetch("g:X1", outdir=tmp_path, subfolder=subfolder, client=CLIENT, sources=[source])
    assert source.queries == [] and server.requests == [] and not any(tmp_path.iterdir())


def test_an_outdir_in_a_blast_database_folder_is_refused(server, tmp_path):
    source = Stub("g", Kind.GENOME, [item("g", "X1")])
    with pytest.raises(UsageError, match=r"is in a BLAST database folder"):
        core.fetch("g:X1", outdir=tmp_path / "a.fa.blastdb", client=CLIENT, sources=[source])
    assert source.queries == []


@pytest.mark.parametrize("name", ["report.part", "x.vcf.LOCK", "x.vcf.biodbcore.json", "x.vcf.Biodbcore.json.tmp"])
def test_a_file_name_that_ends_like_a_companion_file_is_a_source_error(server, tmp_path, name):
    files = [RemoteFile(server.add("/0", b"abc"), name, 3, None, "vcf")]
    source = Stub("v", Kind.VARIANTS, [item("v", "X1", Kind.VARIANTS, files)])
    with pytest.raises(SourceError, match=r"^v gave the file name .* for X1, which ends like a file that BioDbCoRe keeps beside a download\.$"):
        core.fetch("v:X1", outdir=tmp_path, client=CLIENT, sources=[source])
    assert server.requests == []


class Answers(Stub):
    def __init__(self, name, answer):
        super().__init__(name, Kind.GENOME)
        self.answer = answer

    def find(self, query, client, limit):
        return self.answer


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (SourceAnswer([], None), "bad gave the total None, which is not a count."),
        (SourceAnswer([], True), "bad gave the total True, which is not a count."),
        (SourceAnswer([], -1), "bad gave the total -1, which is not a count."),
        (SourceAnswer([], 0, None), "bad gave notes that are not a list of texts."),
        (SourceAnswer([], 0, [1]), "bad gave notes that are not a list of texts."),
        (SourceAnswer([], 3, [], "3"), "bad gave the checked count '3' for a total of 3, which is not a count from 0 to the total."),
        (SourceAnswer([], 3, [], -5), "bad gave the checked count -5 for a total of 3, which is not a count from 0 to the total."),
        (SourceAnswer([], 3, [], 4), "bad gave the checked count 4 for a total of 3, which is not a count from 0 to the total."),
        (SourceAnswer([], 3, [], False), "bad gave the checked count False for a total of 3, which is not a count from 0 to the total."),
    ],
)
def test_a_wrong_total_or_wrong_notes_give_a_warning_and_the_other_sources_answer(answer, message):
    result = find(Answers("bad", answer), Stub("g", Kind.GENOME, [item("g", "X1")]), kind="genome", organism="Escherichia coli")
    assert [i.accession for i in result.items] == ["X1"]
    assert result.warnings == [f"bad failed: {message}"]


def test_a_source_that_checked_only_part_of_its_list_says_so():
    result = find(Answers("r", SourceAnswer([], 1001, [], checked=1000)), kind="genome", organism="Escherichia coli")
    assert result.message == "None of the first 1,000 of 1,001 genome found for Escherichia coli (562) in r can be fetched."
