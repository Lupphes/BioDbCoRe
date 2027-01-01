import gzip
import json

from biodbcore.sources.alphafold import Alphafold
from biodbcore.sources.rcsb import Rcsb
from biodbcore.sources.uniprot import Uniprot
from conftest import DATA, saved

REVIEWED = {4932: 3, 559292: 3, 562: 0}
REVIEWED_FASTA = gzip.compress(b"".join(f">sp|P0000{n}|T{n}_YEAST t\nMKV\n".encode() for n in range(3)))
MODEL = b"data_AF-P00330-F1\n_atom_site.label_seq_id\n" + b"1\n" * 348
ENTRY = gzip.compress(b"data_4W6Z\n_atom_site.label_seq_id\n" + b"1\n" * 347)


def protein_sources(server):
    return [
        Uniprot(rest=f"{server.url}/uniprotkb"),
        Alphafold(api=f"{server.url}/alphafold/api"),
        Rcsb(search=f"{server.url}/rcsb/search", data=f"{server.url}/rcsb/graphql", files=f"{server.url}/rcsb/files"),
    ]


def serve_proteins(server):
    server.add("/uniprotkb/search", handler=_uniprot_search)
    server.add("/uniprotkb/P00330.fasta", (DATA / "uniprot/P00330.fasta.gz").read_bytes())
    server.add("/uniprotkb/stream", REVIEWED_FASTA)
    prediction = saved("alphafold/prediction-P00330.json").replace("https://alphafold.ebi.ac.uk", f"{server.url}/alphafold")
    server.add("/alphafold/api/prediction/P00330", prediction)
    server.add("/alphafold/api/prediction/AF-P00330-F1", prediction)
    server.add("/alphafold/files/AF-P00330-F1-model_v6.cif", handler=_model)
    server.add("/rcsb/search", handler=_rcsb_search)
    server.add("/rcsb/graphql", handler=_entries)
    server.add("/rcsb/files/4W6Z.cif.gz", ENTRY, headers={"Content-Type": "application/gzip"})


def _uniprot_search(query):
    text = query["query"]
    if text == "accession:P00330":
        return saved("uniprot/search-P00330.json")
    if text.startswith("accession:"):
        return saved("uniprot/search-A0A000ZZZ9.json")
    taxonomy_id = int(text.removeprefix("taxonomy_id:").split()[0])
    return 200, '{"results":[]}', {"X-Total-Results": str(REVIEWED.get(taxonomy_id, 0))}


def _model(query, headers):
    if headers.get("Accept-Encoding") == "gzip":
        return 200, gzip.compress(MODEL), {"Content-Encoding": "gzip"}
    return 200, MODEL


def _rcsb_search(query):
    if '"value":"P00330"' in query["json"]:
        return saved("rcsb/search-P00330.json")
    return 204, ""


def _entries(query):
    every = json.loads(saved("rcsb/entries-P00330.json"))["data"]["entries"]
    wanted = [e for e in every if f'"{e["rcsb_id"]}"' in query["query"]]
    return json.dumps({"data": {"entries": wanted}})
