import json

from ..accessions import PDB, PROTEIN, STRUCTURE_BY_ORGANISM, matches, refuse_unless_accepted
from ..errors import SourceError, UsageError
from ..http import hosts_for, json_body
from ..model import Item, Kind, RemoteFile, SourceAnswer

SEARCH = "https://search.rcsb.org/rcsbsearch/v2/query"
DATA = "https://data.rcsb.org/graphql"
FILES = "https://files.rcsb.org/download"
IDENTIFIERS = "rcsb_polymer_entity_container_identifiers.reference_sequence_identifiers"
MAX_ROWS = 1000
FIELDS = (
    "rcsb_id struct{title} exptl{method} "
    "rcsb_entry_info{resolution_combined deposited_polymer_monomer_count} rcsb_accession_info{initial_release_date}"
)


class Rcsb:
    name = "rcsb"
    kind = Kind.STRUCTURE

    def __init__(self, search=SEARCH, data=DATA, files=FILES):
        self.search, self.data, self.files = search, data, files
        self.hosts = hosts_for(["rcsb.org"], search, data, files)

    def accepts(self, accession):
        return matches(PDB, accession) or matches(PROTEIN, accession)

    def find(self, query, client, limit):
        refuse_unless_accepted(self, query.accession)
        if not query.accession:
            raise UsageError(STRUCTURE_BY_ORGANISM)
        if matches(PDB, query.accession):
            items = self._entries(client, [query.accession])
            return SourceAnswer(items, len(items))
        ids, total = self._search(client, query.accession, limit)
        items = self._entries(client, ids) if ids else []
        missing = sorted(set(ids) - {item.accession for item in items}, key=ids.index)
        notes = [f"RCSB gave no details for {', '.join(missing)}."] if missing else []
        return SourceAnswer(items, total, notes)

    def _search(self, client, accession, limit):
        body = {
            "query": {
                "type": "group",
                "logical_operator": "and",
                "nodes": [
                    _exact(f"{IDENTIFIERS}.database_accession", accession),
                    _exact(f"{IDENTIFIERS}.database_name", "UniProt"),
                ],
            },
            "return_type": "entry",
            "request_options": {
                "paginate": {"start": 0, "rows": min(limit, MAX_ROWS)},
                "sort": [{"sort_by": "rcsb_accession_info.initial_release_date", "direction": "desc"}],
            },
        }
        response = client.get(self.search, params={"json": json.dumps(body, separators=(",", ":"))})
        if response.status_code == 204:
            return [], 0
        if response.status_code != 200:
            raise SourceError(f"RCSB search answered HTTP {response.status_code} for {accession}.")
        answer = json_body(response, "RCSB", accession)
        try:
            ids, total = [row["identifier"] for row in answer["result_set"]], answer["total_count"]
        except (KeyError, TypeError) as error:
            raise SourceError(f"RCSB gave an answer without {error} for {accession}.") from None
        if isinstance(total, bool) or not isinstance(total, int) or total < 0 or not all(isinstance(i, str) and matches(PDB, i) for i in ids):
            raise SourceError(f"RCSB gave an unexpected answer for {accession}.")
        return ids, total

    def _entries(self, client, ids):
        listed = ",".join(f'"{i}"' for i in ids)
        response = client.get(self.data, params={"query": f"{{entries(entry_ids:[{listed}]){{{FIELDS}}}}}"})
        if response.status_code != 200:
            raise SourceError(f"RCSB answered HTTP {response.status_code} for {', '.join(ids)}.")
        names = ", ".join(ids)
        answer = json_body(response, "RCSB", names)
        errors = answer.get("errors") if isinstance(answer, dict) else None
        if not isinstance(answer, dict) or not isinstance(errors, (list, type(None))):
            raise SourceError(f"RCSB gave an unexpected answer for {names}.")
        if errors:
            messages = [e["message"] for e in errors if isinstance(e, dict) and isinstance(e.get("message"), str)]
            raise SourceError("RCSB refused the query" + (": " + "; ".join(messages) if messages else "."))
        try:
            found = {entry["rcsb_id"]: entry for entry in answer["data"]["entries"] or []}
            return [self._item(found[i]) for i in ids if i in found]
        except (KeyError, TypeError, AttributeError) as error:
            raise SourceError(f"RCSB gave an answer without {error} for {names}.") from None

    def _item(self, entry):
        accession = entry["rcsb_id"]
        info = entry.get("rcsb_entry_info") or {}
        resolution = (info.get("resolution_combined") or [None])[0]
        method = ", ".join(e["method"] for e in entry.get("exptl") or [])
        details = {
            "method": method,
            "resolution": resolution,
            "released": ((entry.get("rcsb_accession_info") or {}).get("initial_release_date") or "")[:10],
            "residues": info.get("deposited_polymer_monomer_count"),
        }
        label = f"{method} {resolution} Å" if resolution is not None else method
        remote = RemoteFile(f"{self.files}/{accession}.cif.gz", f"{accession}.cif.gz", None, None, "cif.gz")
        title = (entry.get("struct") or {}).get("title", "")
        return Item(self.name, accession, self.kind, title, (remote,), label=label, details=details)


def _exact(attribute, value):
    return {"type": "terminal", "service": "text", "parameters": {"attribute": attribute, "operator": "exact_match", "value": value}}
