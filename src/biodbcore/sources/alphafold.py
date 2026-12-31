from urllib.parse import urlsplit

from ..accessions import ALPHAFOLD, PROTEIN, STRUCTURE_BY_ORGANISM, matches, refuse_unless_accepted
from ..errors import SourceError, UsageError
from ..http import hosts_for, json_body
from ..model import Item, Kind, RemoteFile, SourceAnswer

API = "https://alphafold.ebi.ac.uk/api"


class Alphafold:
    name = "alphafold"
    kind = Kind.STRUCTURE

    def __init__(self, api=API):
        self.api = api
        self.hosts = hosts_for(["ebi.ac.uk"], api)

    def accepts(self, accession):
        return matches(PROTEIN, accession) or matches(ALPHAFOLD, accession)

    def find(self, query, client, limit):
        refuse_unless_accepted(self, query.accession)
        if not query.accession:
            raise UsageError(STRUCTURE_BY_ORGANISM)
        response = client.get(f"{self.api}/prediction/{query.accession}")
        if response.status_code == 404:
            return SourceAnswer([], 0)
        if response.status_code != 200:
            raise SourceError(f"AlphaFold answered HTTP {response.status_code} for {query.accession}.")
        wanted = query.accession if matches(ALPHAFOLD, query.accession) else None
        try:
            items = [
                self._item(entry)
                for entry in json_body(response, "AlphaFold", query.accession)
                if matches(ALPHAFOLD, entry.get("entryId", ""))
                and _belongs(entry["entryId"], query.accession, wanted)
                and entry.get("uniprotAccession", _protein(entry["entryId"])) == _protein(entry["entryId"])
            ]
        except (KeyError, TypeError, AttributeError) as error:
            raise SourceError(f"AlphaFold gave an answer without {error} for {query.accession}.") from None
        items.sort(key=lambda item: item.accession)
        return SourceAnswer(items[:limit], len(items))

    def _item(self, entry):
        version = entry["latestVersion"]
        url = entry["cifUrl"]
        model = f"{entry['entryId']}-model_v{version}.cif"
        address = _address(url)
        if not (address and address.scheme in ("https", "http") and address.netloc and not address.query and not address.fragment and address.path.endswith(f"/{model}")):
            raise SourceError(f"AlphaFold gave the file address {url!r}, which is not the model file of {entry['entryId']}.")
        remote = RemoteFile(url, f"{model}.gz", None, None, "cif.gz", "gzip")
        details = {
            "uniprot_accession": entry.get("uniprotAccession"),
            "organism": entry.get("organismScientificName"),
            "taxonomy_id": entry.get("taxId"),
            "gene": entry.get("gene"),
            "residues": entry["uniprotEnd"] - entry["uniprotStart"] + 1,
            "mean_plddt": entry.get("globalMetricValue"),
            "model_version": version,
        }
        title = f"AlphaFold model of {entry.get('uniprotDescription') or entry.get('uniprotAccession')}"
        return Item(self.name, entry["entryId"], self.kind, title, (remote,), details=details)


def _protein(entry_id):
    return entry_id.removeprefix("AF-").rpartition("-F")[0]


def _belongs(entry_id, accession, wanted):
    if wanted:
        return entry_id == wanted
    return entry_id.startswith(f"AF-{accession}-")


def _address(url):
    if not isinstance(url, str):
        return None
    try:
        return urlsplit(url)
    except ValueError:
        return None
