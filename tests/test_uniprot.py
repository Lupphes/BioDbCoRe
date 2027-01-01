import json

import pytest

from biodbcore.errors import SourceError
from biodbcore.http import Client
from biodbcore.model import Kind, Organism, Query
from biodbcore.sources.uniprot import Uniprot
from conftest import saved

CLIENT = Client(rates={"127.0.0.1": 1000.0})


def source(server):
    return Uniprot(rest=f"{server.url}/uniprotkb")


def searches(server):
    return [r["query"] for r in server.requests if r["path"] == "/uniprotkb/search"]


@pytest.mark.parametrize("accession", ["P00330", "Q6GZX4", "A0A023GPI8", "reviewed-559292"])
def test_accepts_uniprot_accessions(accession):
    assert Uniprot().accepts(accession)


@pytest.mark.parametrize("accession", ["P0033", "p00330", "4W6Z", "GCF_000146045.2", "reviewed-", "AF-P00330-F1"])
def test_refuses_other_text(accession):
    assert not Uniprot().accepts(accession)


def test_accession_gives_the_fasta_file(server):
    server.add("/uniprotkb/search", saved("uniprot/search-P00330.json"))
    answer = source(server).find(Query(accession="P00330"), CLIENT, 10)
    assert searches(server)[0]["query"] == "accession:P00330"
    assert answer.total == 1
    item = answer.items[0]
    assert (item.id, item.kind, item.title) == ("uniprot:P00330", Kind.PROTEIN, "Alcohol dehydrogenase 1")
    assert item.details == {
        "entry_name": "ADH1_YEAST",
        "organism": "Saccharomyces cerevisiae (strain ATCC 204508 / S288c)",
        "taxonomy_id": 559292,
        "length": 348,
        "reviewed": True,
    }
    (remote,) = item.files
    assert (remote.name, remote.bytes, remote.md5, remote.format, remote.encoding) == (
        "P00330.fasta.gz",
        None,
        None,
        "fasta.gz",
        "identity",
    )
    assert remote.url == f"{server.url}/uniprotkb/P00330.fasta?compressed=true"


def test_unknown_accession_gives_no_items(server):
    server.add("/uniprotkb/search", saved("uniprot/search-A0A000ZZZ9.json"))
    answer = source(server).find(Query(accession="A0A000ZZZ9"), CLIENT, 10)
    assert answer.items == [] and answer.total == 0


def test_uniprot_error_text_is_passed_on(server):
    server.add("/uniprotkb/search", handler=lambda q: (400, saved("uniprot/search-invalid.json")))
    with pytest.raises(SourceError) as error:
        source(server).find(Query(accession="P00330"), CLIENT, 10)
    assert str(error.value) == (
        "UniProt refused the query accession:P00330: "
        "The 'accession' filter value 'XX' has invalid format. It should be a valid UniProtKB accession"
    )


def count_answer(total):
    return lambda q: (200, '{"results":[]}', {"X-Total-Results": str(total)})


def test_organism_gives_one_item_with_the_count(server):
    server.add("/uniprotkb/search", handler=count_answer(6733))
    yeast = Organism(559292, "Saccharomyces cerevisiae S288C")
    answer = source(server).find(Query(kind=Kind.PROTEIN, organism=yeast), CLIENT, 10)
    assert searches(server) == [{"query": "taxonomy_id:559292 AND reviewed:true", "size": "0", "format": "json"}]
    assert answer.total == 1
    item = answer.items[0]
    assert item.id == "uniprot:reviewed-559292"
    assert item.title == "Reviewed proteins of Saccharomyces cerevisiae S288C (559292)"
    assert item.label == "6,733 proteins"
    assert item.details == {"taxonomy_id": 559292, "proteins": 6733}
    (remote,) = item.files
    assert (remote.name, remote.bytes, remote.md5, remote.format) == ("reviewed-559292.fasta.gz", None, None, "fasta.gz")
    assert remote.url == (
        f"{server.url}/uniprotkb/stream?query=taxonomy_id%3A559292%20AND%20reviewed%3Atrue&format=fasta&compressed=true"
    )


def test_reviewed_accession_is_the_same_item(server):
    server.add("/uniprotkb/search", handler=count_answer(6733))
    answer = source(server).find(Query(accession="reviewed-559292"), CLIENT, 10)
    assert [i.id for i in answer.items] == ["uniprot:reviewed-559292"]
    assert answer.items[0].title == "Reviewed proteins of taxonomy id 559292"


def test_organism_without_reviewed_proteins_gives_a_note(server):
    server.add("/uniprotkb/search", handler=count_answer(0))
    answer = source(server).find(Query(kind=Kind.PROTEIN, organism=Organism(1000, "Thiorhodospira")), CLIENT, 10)
    assert answer.items == [] and answer.total == 0
    assert answer.notes == ["UniProt lists no reviewed proteins for Thiorhodospira (1000)."]


@pytest.mark.parametrize(
    "accession,note",
    [
        ("Q15086", "Q15086 is no longer an active UniProt entry (merged). Use P04637."),
        ("P62988", "P62988 is no longer an active UniProt entry (demerged). Use P0CG47, P0CG48, P62979 or P62987."),
    ],
)
def test_inactive_accession_gives_a_note_and_no_item(server, accession, note):
    server.add("/uniprotkb/search", saved(f"uniprot/search-{accession}.json"))
    answer = source(server).find(Query(accession=accession), CLIENT, 10)
    assert (answer.items, answer.total, answer.notes) == ([], 0, [note])


def test_deleted_accession_gives_a_note(server):
    row = '{"results":[{"entryType":"Inactive","primaryAccession":"P1A2B3","inactiveReason":{"inactiveReasonType":"DELETED"}}]}'
    server.add("/uniprotkb/search", row)
    answer = source(server).find(Query(accession="P1A2B3"), CLIENT, 10)
    assert answer.notes == ["P1A2B3 is no longer an active UniProt entry (deleted)."]


@pytest.mark.parametrize(
    "body,message",
    [
        ("<html>busy</html>", "UniProt did not answer with JSON for accession:P00330."),
        ('{"results":[{"entryType":"UniProtKB reviewed (Swiss-Prot)"}]}', "UniProt gave an answer without 'primaryAccession' for P00330."),
    ],
)
def test_unexpected_answer_is_a_source_error(server, body, message):
    server.add("/uniprotkb/search", body)
    with pytest.raises(SourceError) as error:
        source(server).find(Query(accession="P00330"), CLIENT, 10)
    assert str(error.value) == message


def test_entry_without_protein_description_has_an_empty_title(server):
    row = '{"results":[{"entryType":"UniProtKB unreviewed (TrEMBL)","primaryAccession":"A0A0B1","proteinDescription":null}]}'
    server.add("/uniprotkb/search", row)
    (item,) = source(server).find(Query(accession="A0A0B1"), CLIENT, 10).items
    assert (item.title, item.details["reviewed"]) == ("", False)


@pytest.mark.parametrize("field", ["organism", "sequence", "entryType"])
def test_entry_with_an_empty_field_still_gives_the_item(server, field):
    row = {"entryType": "UniProtKB reviewed (Swiss-Prot)", "primaryAccession": "P00330", field: None}
    server.add("/uniprotkb/search", json.dumps({"results": [row]}))
    (item,) = source(server).find(Query(accession="P00330"), CLIENT, 10).items
    assert item.accession == "P00330" and item.details[{"organism": "organism", "sequence": "length", "entryType": "reviewed"}[field]] in (None, False)
