from urllib.parse import quote

from ..accessions import PROTEIN, REVIEWED, matches
from ..errors import SourceError
from ..model import Item, Kind, RemoteFile, SourceAnswer

REST = "https://rest.uniprot.org/uniprotkb"
FIELDS = "accession,id,protein_name,organism_name,organism_id,length,reviewed"


class Uniprot:
    name = "uniprot"
    kind = Kind.PROTEIN

    def __init__(self, rest=REST):
        self.rest = rest

    def accepts(self, accession):
        return matches(PROTEIN, accession) or matches(REVIEWED, accession)

    def find(self, query, client, limit):
        if query.accession and matches(REVIEWED, query.accession):
            taxonomy_id = int(query.accession.removeprefix("reviewed-"))
            return self._reviewed(client, taxonomy_id, f"taxonomy id {taxonomy_id}")
        if query.accession:
            return self._entry(client, query.accession)
        return self._reviewed(client, query.organism.taxonomy_id, str(query.organism))

    def _entry(self, client, accession):
        text = f"accession:{accession}"
        rows = _search(client, self.rest, {"query": text, "fields": FIELDS, "format": "json"}).json()["results"]
        items = [self._item(row) for row in rows]
        return SourceAnswer(items, len(items))

    def _item(self, row):
        accession = row["primaryAccession"]
        description = row.get("proteinDescription", {})
        name = description.get("recommendedName") or (description.get("submissionNames") or [{}])[0]
        details = {
            "entry_name": row.get("uniProtkbId"),
            "organism": row.get("organism", {}).get("scientificName"),
            "taxonomy_id": row.get("organism", {}).get("taxonId"),
            "length": row.get("sequence", {}).get("length"),
            "reviewed": row.get("entryType", "").startswith("UniProtKB reviewed"),
        }
        remote = RemoteFile(f"{self.rest}/{accession}.fasta?compressed=true", f"{accession}.fasta.gz", None, None, "fasta.gz")
        return Item(self.name, accession, self.kind, name.get("fullName", {}).get("value", ""), (remote,), details=details)

    def _reviewed(self, client, taxonomy_id, organism):
        text = f"taxonomy_id:{taxonomy_id} AND reviewed:true"
        response = _search(client, self.rest, {"query": text, "size": 0, "format": "json"})
        total = int(response.headers["X-Total-Results"])
        if total == 0:
            return SourceAnswer([], 0, [f"UniProt lists no reviewed proteins for {organism}."])
        url = f"{self.rest}/stream?query={quote(text, safe='')}&format=fasta&compressed=true"
        accession = f"reviewed-{taxonomy_id}"
        remote = RemoteFile(url, f"{accession}.fasta.gz", None, None, "fasta.gz")
        item = Item(
            self.name,
            accession,
            self.kind,
            f"Reviewed proteins of {organism}",
            (remote,),
            label=f"{total:,} proteins",
            details={"taxonomy_id": taxonomy_id, "proteins": total},
        )
        return SourceAnswer([item], 1)


def _search(client, rest, params):
    response = client.get(f"{rest}/search", params=params)
    if response.status_code != 200:
        try:
            reason = "; ".join(response.json()["messages"])
        except (ValueError, KeyError, TypeError):
            reason = f"HTTP {response.status_code}"
        raise SourceError(f"UniProt refused the query {params['query']}: {reason}")
    return response
