import pytest

from biodbcore import toolset
from biodbcore.errors import FetchError, UsageError
from biodbcore.model import Item, Kind, Organism, RemoteFile
from biodbcore.organism import AmbiguousOrganism
from test_core import CLIENT, MD5, Stub

LONG = "x" * 500
URL = "https://ftp.ncbi.nlm.nih.gov/" + "a" * 400 + "/X1.fa.gz"


class LongResolver:
    def resolve(self, client, organism=None, taxonomy_id=None):
        if organism == "Morus":
            raise AmbiguousOrganism("Morus", [Organism(1, LONG, LONG), Organism(2, LONG, LONG)])
        return Organism(4932, LONG, LONG)


def long_source():
    files = (RemoteFile(URL, "X1.fa.gz", 10, MD5, "fa.gz"),)
    found = Item("g", "X1", Kind.GENOME, LONG, files, label=LONG, details={"nested": {"deep": [LONG]}})
    source = Stub("g", Kind.GENOME, [found])
    source.hosts = ("ncbi.nlm.nih.gov",)
    return source


def longest(value, path=""):
    if isinstance(value, dict):
        return max((longest(item, key) for key, item in value.items() if key != "url"), default=0)
    if isinstance(value, list):
        return max((longest(item, path) for item in value), default=0)
    return len(value) if isinstance(value, str) else 0


def test_find_data_cuts_every_source_text_but_keeps_the_address():
    data = toolset.find_data(kind="genome", organism="Yeast", client=CLIENT, sources=[long_source()], resolver=LongResolver())
    assert longest(data) == 200
    assert data["items"][0]["files"][0]["url"] == URL


def test_find_data_cuts_the_lines_of_several_taxa():
    with pytest.raises(UsageError) as error:
        toolset.find_data(kind="genome", organism="Morus", client=CLIENT, sources=[long_source()], resolver=LongResolver())
    assert max(len(line) for line in str(error.value).splitlines()) <= 200
    assert str(error.value).splitlines()[-1] == "Use --taxonomy_id."


def test_fetch_data_cuts_the_lines_of_a_fetch_error(tmp_path, monkeypatch):
    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))

    def failing(*args, **kwargs):
        raise FetchError(LONG + "\n" + LONG)

    monkeypatch.setattr(toolset.core, "fetch_file", failing)
    with pytest.raises(FetchError) as error:
        toolset.fetch_data("g:X1", client=CLIENT, sources=[long_source()])
    assert [len(line) for line in str(error.value).splitlines()] == [200, 200]


def test_blast_local_refuses_a_query_that_is_not_a_regular_file(tmp_path, monkeypatch):
    import os

    monkeypatch.setenv("BIODBCORE_DATA_DIR", str(tmp_path))
    os.mkfifo(tmp_path / "pipe.fa")
    (tmp_path / "db.fa").write_text(">a\nMSIP\n")
    with pytest.raises(UsageError, match=r"^The query pipe\.fa is not a regular file\.$"):
        toolset.blast_local(query="pipe.fa", database="db.fa")
