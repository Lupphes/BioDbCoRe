from biodbcore.model import Item, Kind, RemoteFile, SourceAnswer


class TestGenomes:
    name = "test-genomes"
    kind = Kind.GENOME

    def accepts(self, accession):
        return accession.startswith("TEST_")

    def find(self, query, client, limit):
        file = RemoteFile(url="http://127.0.0.1:9/none", name="t.fa", bytes=4, md5=None, format="fasta")
        return SourceAnswer(items=[Item(self.name, "TEST_1", self.kind, "test genome", (file,))], total=1)
