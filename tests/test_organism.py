import pytest

from biodbcore.accessions import route
from biodbcore.errors import BioDbCoReError, UsageError
from biodbcore.http import Client
from biodbcore.model import Kind
from biodbcore.organism import AmbiguousOrganism, Resolver
from conftest import saved


def resolver(server):
    for name in ("Saccharomyces cerevisiae", "Morus", "Notanorganism xyz", "4932", "562", "999999999"):
        server.add(f"/datasets/taxonomy/taxon/{name}", saved(f"ncbi/taxon-{name.replace(' ', '_')}.json"))
    return Resolver(api=f"{server.url}/datasets"), Client(rates={"127.0.0.1": 1000.0})


def test_name_resolves_to_one_taxon(server):
    res, client = resolver(server)
    organism = res.resolve(client, organism="Saccharomyces cerevisiae")
    assert organism.taxonomy_id == 4932
    assert organism.name == "Saccharomyces cerevisiae"
    assert str(organism) == "Saccharomyces cerevisiae (4932)"


def test_taxonomy_id_resolves_to_its_name(server):
    res, client = resolver(server)
    assert str(res.resolve(client, taxonomy_id=562)) == "Escherichia coli (562)"


def test_name_with_several_taxa_gives_candidates(server):
    res, client = resolver(server)
    with pytest.raises(AmbiguousOrganism) as error:
        res.resolve(client, organism="Morus")
    assert [c.taxonomy_id for c in error.value.candidates] == [3497, 37577]
    assert "3497" in str(error.value) and "37577" in str(error.value)


@pytest.mark.parametrize("kwargs", [{"organism": "Notanorganism xyz"}, {"taxonomy_id": 999999999}])
def test_unknown_organism(server, kwargs):
    res, client = resolver(server)
    with pytest.raises(UsageError, match="Unknown organism"):
        res.resolve(client, **kwargs)


class Stub:
    def __init__(self, name, kind, pattern):
        self.name, self.kind, self.pattern = name, kind, pattern

    def accepts(self, accession):
        import re

        return re.fullmatch(self.pattern, accession) is not None


def test_route_by_pattern():
    from biodbcore import accessions

    sources = [
        Stub("ncbi-genomes", Kind.GENOME, accessions.GENOME),
        Stub("ena-reads", Kind.READS, accessions.RUN),
        Stub("ena-variants", Kind.VARIANTS, accessions.VARIANTS),
    ]
    assert route("GCF_000146045.2", sources).name == "ncbi-genomes"
    assert route("SRR9330836", sources).name == "ena-reads"
    assert route("ERZ290008", sources).name == "ena-variants"
    assert route("PRJEB13488", sources).name == "ena-variants"
    with pytest.raises(UsageError, match="Unknown accession: XYZ1"):
        route("XYZ1", sources)


def test_html_instead_of_json_is_a_source_error(server):
    from biodbcore.errors import SourceError

    server.add("/datasets/taxonomy/taxon/4932", "<html>maintenance</html>")
    with pytest.raises(SourceError, match=r"^NCBI Datasets did not answer with JSON for the organism 4932\.$"):
        Resolver(api=f"{server.url}/datasets").resolve(Client(rates={"127.0.0.1": 1000.0}), taxonomy_id=4932)


@pytest.mark.parametrize(("name", "message"), [("   ", "The organism name is empty"), ("../../genome/accession/GCF_000146045.2/links", "Use --taxonomy_id")])
def test_an_empty_name_or_a_name_with_a_slash_is_refused_before_any_request(server, name, message):
    res, client = resolver(server)
    with pytest.raises(UsageError, match=message):
        res.resolve(client, organism=name)
    assert server.requests == []


def test_the_whole_name_is_quoted(server):
    res, client = resolver(server)
    with pytest.raises(BioDbCoReError):
        res.resolve(client, organism="Saccharomyces cerevisiae?x=1#y")
    assert server.requests[0]["full_path"].endswith("/taxonomy/taxon/Saccharomyces%20cerevisiae%3Fx%3D1%23y")
