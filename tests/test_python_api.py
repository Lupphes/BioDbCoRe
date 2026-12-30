from biodbcore import core
from biodbcore.http import Client
from biodbcore.sources.ena_variants import EnaVariants
from biodbcore.sources.ncbi_genomes import NcbiGenomes
from conftest import saved
from test_ncbi_genomes import serve_ncbi


def test_core_find_writes_nothing_to_stdout(server, capfd):
    serve_ncbi(server, [4932])
    text = saved("ena/variants-ERZ290008.tsv")
    server.add("/ena/search", handler=lambda q: text)
    sources = [NcbiGenomes(api=f"{server.url}/datasets"), EnaVariants(portal=f"{server.url}/ena")]
    client = Client(rates={"127.0.0.1": 1000.0})
    genome = core.find(accession="GCF_000146045.2", client=client, sources=sources)
    variants = core.find(accession="ERZ290008", client=client, sources=sources)
    assert genome.items[0].id == "ncbi-genomes:GCF_000146045.2"
    assert variants.items[0].id == "ena-variants:ERZ290008"
    assert capfd.readouterr().out == ""
