import json

import pytest

from biodbcore.accessions import STRUCTURE_BY_ORGANISM
from biodbcore.errors import SourceError, UsageError
from biodbcore.http import Client
from biodbcore.model import Kind, Organism, Query
from biodbcore.sources.alphafold import Alphafold
from conftest import saved

CLIENT = Client(rates={"127.0.0.1": 1000.0})


def source(server):
    return Alphafold(api=f"{server.url}/api")


@pytest.mark.parametrize("accession", ["P00330", "A0A023GPI8", "AF-P00330-F1", "AF-A0A023GPI8-F12", "AF-P04637-2-F1"])
def test_accepts_uniprot_accessions_and_model_ids(accession):
    assert Alphafold().accepts(accession)


@pytest.mark.parametrize("accession", ["4W6Z", "AF-P00330", "AF-0000000002907915", "reviewed-559292"])
def test_refuses_other_text(accession):
    assert not Alphafold().accepts(accession)


def test_accession_gives_the_model_of_the_alphafold_database(server):
    server.add("/api/prediction/P00330", saved("alphafold/prediction-P00330.json"))
    answer = source(server).find(Query(accession="P00330"), CLIENT, 10)
    assert answer.total == 1
    item = answer.items[0]
    assert (item.id, item.kind, item.title) == ("alphafold:AF-P00330-F1", Kind.STRUCTURE, "AlphaFold model of Alcohol dehydrogenase 1")
    assert item.details == {
        "uniprot_accession": "P00330",
        "organism": "Saccharomyces cerevisiae (strain ATCC 204508 / S288c)",
        "taxonomy_id": 559292,
        "gene": "ADH1",
        "residues": 348,
        "mean_plddt": 96.38,
        "model_version": 6,
    }
    (remote,) = item.files
    assert (remote.name, remote.bytes, remote.md5, remote.format, remote.encoding) == (
        "AF-P00330-F1-model_v6.cif.gz",
        None,
        None,
        "cif.gz",
        "gzip",
    )
    assert remote.url == "https://alphafold.ebi.ac.uk/files/AF-P00330-F1-model_v6.cif"


def test_model_id_gives_the_same_item(server):
    server.add("/api/prediction/AF-P00330-F1", saved("alphafold/prediction-P00330.json"))
    answer = source(server).find(Query(accession="AF-P00330-F1"), CLIENT, 10)
    assert [i.id for i in answer.items] == ["alphafold:AF-P00330-F1"]


def test_accession_without_model_gives_no_items(server):
    server.add("/api/prediction/A0A000ZZZ9", handler=lambda q: (404, "{}"))
    answer = source(server).find(Query(accession="A0A000ZZZ9"), CLIENT, 10)
    assert answer.items == [] and answer.total == 0


def test_other_answer_is_an_error(server):
    server.add("/api/prediction/P00330", handler=lambda q: (403, "Forbidden"))
    with pytest.raises(SourceError, match="AlphaFold answered HTTP 403 for P00330."):
        source(server).find(Query(accession="P00330"), CLIENT, 10)


def test_organism_is_refused_with_the_way_to_find_structures():
    with pytest.raises(UsageError) as error:
        Alphafold().find(Query(kind=Kind.STRUCTURE, organism=Organism(4932, "S")), CLIENT, 10)
    assert str(error.value) == STRUCTURE_BY_ORGANISM


def test_isoform_models_are_kept(server):
    entry = json.loads(saved("alphafold/prediction-P00330.json"))[0]
    isoform = entry | {
        "entryId": "AF-P00330-2-F1",
        "uniprotAccession": "P00330-2",
        "cifUrl": "https://alphafold.ebi.ac.uk/files/AF-P00330-2-F1-model_v6.cif",
    }
    server.add("/api/prediction/P00330", json.dumps([entry, isoform]))
    answer = source(server).find(Query(accession="P00330"), CLIENT, 10)
    assert [i.id for i in answer.items] == ["alphafold:AF-P00330-2-F1", "alphafold:AF-P00330-F1"]
    assert answer.items[0].files[0].name == "AF-P00330-2-F1-model_v6.cif.gz"


@pytest.mark.parametrize(
    "body,message",
    [
        ("<html>busy</html>", "AlphaFold did not answer with JSON for P00330."),
        ('[{"entryId":"AF-P00330-F1"}]', "AlphaFold gave an answer without 'latestVersion' for P00330."),
    ],
)
def test_unexpected_answer_is_a_source_error(server, body, message):
    server.add("/api/prediction/P00330", body)
    with pytest.raises(SourceError) as error:
        source(server).find(Query(accession="P00330"), CLIENT, 10)
    assert str(error.value) == message


def test_model_of_another_protein_is_left_out(server):
    entry = json.loads(saved("alphafold/prediction-P00330.json"))[0]
    other = entry | {"entryId": "AF-P04637-F1", "uniprotAccession": "P04637"}
    server.add("/api/prediction/P00330", json.dumps([entry, other]))
    answer = source(server).find(Query(accession="P00330"), CLIENT, 10)
    assert [i.id for i in answer.items] == ["alphafold:AF-P00330-F1"]


def test_entry_whose_protein_is_another_is_left_out(server):
    entry = json.loads(saved("alphafold/prediction-P00330.json"))[0]
    server.add("/api/prediction/P00330", json.dumps([entry | {"uniprotAccession": "P04637"}]))
    assert source(server).find(Query(accession="P00330"), CLIENT, 10).items == []


@pytest.mark.parametrize(
    "url",
    [
        None,
        7,
        "ftp://alphafold.ebi.ac.uk/files/AF-P00330-F1-model_v6.cif",
        "https://alphafold.ebi.ac.uk/files/AF-P04637-F1-model_v6.cif",
        "https://alphafold.ebi.ac.uk/files/AF-P04637-F1-model_v6.cif#/AF-P00330-F1-model_v6.cif",
        "https://alphafold.ebi.ac.uk/files/AF-P04637-F1-model_v6.cif?/AF-P00330-F1-model_v6.cif",
        "https:/files/AF-P00330-F1-model_v6.cif",
    ],
)
def test_file_address_that_does_not_fit_the_model_is_a_source_error(server, url):
    entry = json.loads(saved("alphafold/prediction-P00330.json"))[0]
    server.add("/api/prediction/P00330", json.dumps([entry | {"cifUrl": url}]))
    with pytest.raises(SourceError) as error:
        source(server).find(Query(accession="P00330"), CLIENT, 10)
    assert str(error.value) == f"AlphaFold gave the file address {url!r}, which is not the model file of AF-P00330-F1."
