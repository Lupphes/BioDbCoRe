from urllib.parse import quote

from ..accessions import PROTEIN, REVIEWED, matches, refuse_unless_accepted
from ..errors import SourceError
from ..http import hosts_for, json_body
from ..model import Item, Kind, RemoteFile, SourceAnswer

REST = "https://rest.uniprot.org/uniprotkb"
FIELDS = "accession,id,protein_name,organism_name,organism_id,length,reviewed"


class Uniprot:
    name = "uniprot"
    kind = Kind.PROTEIN

    def __init__(self, rest=REST):
        self.rest = rest
        self.hosts = hosts_for(["uniprot.org"], rest)

    def accepts(self, accession):
        return matches(PROTEIN, accession) or matches(REVIEWED, accession)

    def find(self, query, client, limit):
        refuse_unless_accepted(self, query.accession)
        if query.accession and matches(REVIEWED, query.accession):
            taxonomy_id = int(query.accession.removeprefix("reviewed-"))
            return self._reviewed(client, taxonomy_id, f"taxonomy id {taxonomy_id}")
        if query.accession:
            return self._entry(client, query.accession)
        return self._reviewed(client, query.organism.taxonomy_id, str(query.organism))

    def _entry(self, client, accession):
        text = f"accession:{accession}"
        answer = json_body(_search(client, self.rest, {"query": text, "fields": FIELDS, "format": "json"}), "UniProt", text)
        items, notes = [], []
        try:
            for row in answer["results"]:
                if row.get("entryType") == "Inactive":
                    notes.append(_inactive(row))
                else:
                    items.append(self._item(row))
        except (KeyError, TypeError, AttributeError) as error:
            raise SourceError(f"UniProt gave an answer without {error} for {accession}.") from None
        return SourceAnswer(items, len(items), notes)

    def _item(self, row):
        accession = row["primaryAccession"]
        description = row.get("proteinDescription") or {}
        name = description.get("recommendedName") or (description.get("submissionNames") or [{}])[0]
        details = {
            "entry_name": row.get("uniProtkbId"),
            "organism": (row.get("organism") or {}).get("scientificName"),
            "taxonomy_id": (row.get("organism") or {}).get("taxonId"),
            "length": (row.get("sequence") or {}).get("length"),
            "reviewed": (row.get("entryType") or "").startswith("UniProtKB reviewed"),
        }
        remote = RemoteFile(f"{self.rest}/{accession}.fasta?compressed=true", f"{accession}.fasta.gz", None, None, "fasta.gz")
        return Item(self.name, accession, self.kind, name.get("fullName", {}).get("value", ""), (remote,), details=details)

    def _reviewed(self, client, taxonomy_id, organism):
        text = f"taxonomy_id:{taxonomy_id} AND reviewed:true"
        response = _search(client, self.rest, {"query": text, "size": 0, "format": "json"})
        try:
            total = int(response.headers["X-Total-Results"])
        except (KeyError, ValueError):
            raise SourceError(f"UniProt gave no count of results for {text}.") from None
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


def _inactive(row):
    reason = row.get("inactiveReason") or {}
    text = f"{row['primaryAccession']} is no longer an active UniProt entry ({reason.get('inactiveReasonType', 'no reason given').lower()})."
    replacements = reason.get("mergeDemergeTo") or []
    if replacements:
        text += " Use " + (", ".join(replacements[:-1]) + " or " if len(replacements) > 1 else "") + replacements[-1] + "."
    return text


def _search(client, rest, params):
    response = client.get(f"{rest}/search", params=params)
    if response.status_code != 200:
        try:
            reason = "; ".join(response.json()["messages"])
        except (ValueError, KeyError, TypeError):
            reason = f"HTTP {response.status_code}"
        raise SourceError(f"UniProt refused the query {params['query']}: {reason}")
    return response
