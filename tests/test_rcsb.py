import json

import pytest

from biodbcore.accessions import STRUCTURE_BY_ORGANISM
from biodbcore.errors import SourceError, UsageError
from biodbcore.http import Client
from biodbcore.model import Kind, Organism, Query
from biodbcore.sources.rcsb import Rcsb
from conftest import saved

CLIENT = Client(rates={"127.0.0.1": 1000.0})


def source(server):
    return Rcsb(search=f"{server.url}/search", data=f"{server.url}/graphql", files=f"{server.url}/files")


def searched(server):
    return [json.loads(r["query"]["json"]) for r in server.requests if r["path"] == "/search"]


def asked_for(server):
    return [r["query"]["query"] for r in server.requests if r["path"] == "/graphql"]


@pytest.mark.parametrize("accession", ["4W6Z", "1ABC", "P00330"])
def test_accepts_pdb_ids_and_uniprot_accessions(accession):
    assert Rcsb().accepts(accession)


@pytest.mark.parametrize("accession", ["0ABC", "4W6", "4W6ZA", "4w6z", "AF-P00330-F1"])
def test_refuses_other_text(accession):
    assert not Rcsb().accepts(accession)


def test_uniprot_accession_lists_the_entries_newest_first(server):
    server.add("/search", saved("rcsb/search-P00330.json"))
    server.add("/graphql", saved("rcsb/entries-P00330.json"))
    answer = source(server).find(Query(accession="P00330"), CLIENT, 10)
    (query,) = searched(server)
    nodes = query["query"]["nodes"]
    assert [n["parameters"]["value"] for n in nodes] == ["P00330", "UniProt"]
    assert query["request_options"]["paginate"] == {"start": 0, "rows": 10}
    assert 'entry_ids:["7NTM","7KCB","5ENV","4W6Z"]' in asked_for(server)[0]
    assert answer.total == 4
    assert [i.id for i in answer.items] == ["rcsb:7NTM", "rcsb:7KCB", "rcsb:5ENV", "rcsb:4W6Z"]
    entry = answer.items[3]
    assert (entry.kind, entry.title, entry.label) == (
        Kind.STRUCTURE,
        "YEAST ALCOHOL DEHYDROGENASE I, SACCHAROMYCES CEREVISIAE FERMENTATIVE ENZYME",
        "X-RAY DIFFRACTION 2.4 Å",
    )
    assert entry.details == {"method": "X-RAY DIFFRACTION", "resolution": 2.4, "released": "2014-09-03", "residues": 1388}
    (remote,) = entry.files
    assert (remote.url, remote.name, remote.bytes, remote.md5, remote.format, remote.encoding) == (
        f"{server.url}/files/4W6Z.cif.gz",
        "4W6Z.cif.gz",
        None,
        None,
        "cif.gz",
        "identity",
    )


def test_limit_asks_for_fewer_rows(server):
    server.add("/search", saved("rcsb/search-P00330.json"))
    server.add("/graphql", saved("rcsb/entries-P00330.json"))
    source(server).find(Query(accession="P00330"), CLIENT, 2)
    assert searched(server)[0]["request_options"]["paginate"] == {"start": 0, "rows": 2}


def test_uniprot_accession_without_entries(server):
    server.add("/search", handler=lambda q: (204, ""))
    answer = source(server).find(Query(accession="A0A000ZZZ9"), CLIENT, 10)
    assert answer.items == [] and answer.total == 0
    assert asked_for(server) == []


def test_pdb_id_gives_its_entry(server):
    server.add("/graphql", saved("rcsb/entries-4W6Z.json"))
    answer = source(server).find(Query(accession="4W6Z"), CLIENT, 10)
    assert searched(server) == []
    assert [i.id for i in answer.items] == ["rcsb:4W6Z"]


def test_unknown_pdb_id_gives_no_items(server):
    server.add("/graphql", saved("rcsb/entries-1AAA.json"))
    answer = source(server).find(Query(accession="1AAA"), CLIENT, 10)
    assert answer.items == [] and answer.total == 0


def test_graphql_error_is_a_source_error(server):
    server.add("/graphql", '{"errors":[{"message":"Field \'x\' is undefined"}]}')
    with pytest.raises(SourceError, match="RCSB refused the query: Field 'x' is undefined"):
        source(server).find(Query(accession="4W6Z"), CLIENT, 10)


def test_search_error_is_a_source_error(server):
    server.add("/search", handler=lambda q: (400, '{"status":400,"message":"bad"}'))
    with pytest.raises(SourceError, match="RCSB search answered HTTP 400 for P00330."):
        source(server).find(Query(accession="P00330"), CLIENT, 10)


def test_organism_is_refused_with_the_way_to_find_structures():
    with pytest.raises(UsageError) as error:
        Rcsb().find(Query(kind=Kind.STRUCTURE, organism=Organism(4932, "S")), CLIENT, 10)
    assert str(error.value) == STRUCTURE_BY_ORGANISM


def test_rows_stay_within_the_rcsb_maximum(server):
    server.add("/search", saved("rcsb/search-P00330.json"))
    server.add("/graphql", saved("rcsb/entries-P00330.json"))
    source(server).find(Query(accession="P00330"), CLIENT, 5000)
    assert searched(server)[0]["request_options"]["paginate"] == {"start": 0, "rows": 1000}


@pytest.mark.parametrize(
    "path,body,message",
    [
        ("/search", "<html>busy</html>", "RCSB did not answer with JSON for P00330."),
        ("/search", '{"total_count":1}', "RCSB gave an answer without 'result_set' for P00330."),
        ("/graphql", "<html>busy</html>", "RCSB did not answer with JSON for 7NTM, 7KCB, 5ENV, 4W6Z."),
        ("/graphql", '{"data":{"entries":[{"struct":{}}]}}', "RCSB gave an answer without 'rcsb_id' for 7NTM, 7KCB, 5ENV, 4W6Z."),
        ("/graphql", "[]", "RCSB gave an unexpected answer for 7NTM, 7KCB, 5ENV, 4W6Z."),
        ("/search", '{"total_count":null,"result_set":[]}', "RCSB gave an unexpected answer for P00330."),
        ("/search", '{"total_count":true,"result_set":[]}', "RCSB gave an unexpected answer for P00330."),
        ("/search", '{"total_count":-1,"result_set":[]}', "RCSB gave an unexpected answer for P00330."),
        ("/search", '{"total_count":1,"result_set":[{"identifier":null}]}', "RCSB gave an unexpected answer for P00330."),
        ("/search", '{"total_count":1,"result_set":[{"identifier":"../4W6Z"}]}', "RCSB gave an unexpected answer for P00330."),
        ("/graphql", '{"errors":[null]}', "RCSB refused the query."),
        ("/graphql", '{"errors":"busy"}', "RCSB gave an unexpected answer for 7NTM, 7KCB, 5ENV, 4W6Z."),
    ],
)
def test_unexpected_answer_is_a_source_error(server, path, body, message):
    server.add("/search", saved("rcsb/search-P00330.json"))
    server.add("/graphql", saved("rcsb/entries-P00330.json"))
    server.add(path, body)
    with pytest.raises(SourceError) as error:
        source(server).find(Query(accession="P00330"), CLIENT, 10)
    assert str(error.value) == message


def test_entries_without_details_are_named(server):
    server.add("/search", saved("rcsb/search-P00330.json"))
    server.add("/graphql", '{"data":{"entries":[]}}')
    answer = source(server).find(Query(accession="P00330"), CLIENT, 10)
    assert (answer.items, answer.total) == ([], 4)
    assert answer.notes == ["RCSB gave no details for 7NTM, 7KCB, 5ENV, 4W6Z."]
