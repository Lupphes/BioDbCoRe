from urllib.parse import quote

from .errors import SourceError, UsageError
from .model import Organism

DATASETS = "https://api.ncbi.nlm.nih.gov/datasets/v2"


class AmbiguousOrganism(UsageError):
    def __init__(self, name, candidates):
        self.name = name
        self.candidates = candidates
        listed = ", ".join(f"{c.name} ({c.taxonomy_id}, {c.rank})" for c in candidates)
        super().__init__(f"The name {name} matches several taxa: {listed}.\nUse --taxonomy_id.")


class Resolver:
    def __init__(self, api=DATASETS):
        self.api = api

    def resolve(self, client, organism=None, taxonomy_id=None):
        given = str(taxonomy_id) if taxonomy_id is not None else organism.strip()
        if not given:
            raise UsageError("The organism name is empty.")
        if "/" in given:
            raise UsageError(f"NCBI Datasets cannot look up a name with '/': {given}. Use --taxonomy_id.")
        response = client.get(f"{self.api}/taxonomy/taxon/{quote(given, safe='')}")
        if response.status_code != 200:
            raise SourceError(f"NCBI Datasets answered HTTP {response.status_code} for the organism {given}.")
        try:
            answer = response.json()
        except ValueError:
            raise SourceError(f"NCBI Datasets did not answer with JSON for the organism {given}.") from None
        nodes = [node["taxonomy"] for node in answer.get("taxonomy_nodes", []) if "taxonomy" in node]
        found = [Organism(int(n["tax_id"]), n["organism_name"], n.get("rank")) for n in nodes]
        if not found:
            raise UsageError(f"Unknown organism: {given}.")
        if len(found) > 1:
            raise AmbiguousOrganism(given, found)
        return found[0]
