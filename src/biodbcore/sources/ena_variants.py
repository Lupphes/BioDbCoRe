from ..accessions import VARIANTS, matches
from ..model import Item, Kind, SourceAnswer
from .ena import PORTAL, count, remote_files, search

VARIATION = 'analysis_type="SEQUENCE_VARIATION"'
FIELDS = (
    "analysis_accession",
    "study_accession",
    "scientific_name",
    "tax_id",
    "analysis_title",
    "submitted_ftp",
    "submitted_bytes",
    "submitted_md5",
)
DATA_FORMATS = ("vcf.gz", "vcf.bgz", "vcf", "bcf")
INDEX_FORMATS = ("tbi", "csi")


class EnaVariants:
    name = "ena-variants"
    kind = Kind.VARIANTS

    def __init__(self, portal=PORTAL):
        self.portal = portal

    def accepts(self, accession):
        return matches(VARIANTS, accession)

    def find(self, query, client, limit):
        if query.accession and query.accession.startswith("ERZ"):
            text = f'analysis_accession="{query.accession}"'
        elif query.accession:
            text = f'study_accession="{query.accession}" AND {VARIATION}'
        else:
            text = f"tax_tree({query.organism.taxonomy_id}) AND {VARIATION}"
            if count(client, self.portal, "analysis", text) == 0:
                return SourceAnswer([], 0)
        items = [item for item in map(self._item, search(client, self.portal, "analysis", text, FIELDS)) if item]
        items.sort(key=lambda item: item.accession)
        return SourceAnswer(items[:limit], len(items))

    def _item(self, row):
        files = remote_files(row, "submitted_ftp", "submitted_bytes", "submitted_md5")
        data = [f for f in files if f.format in DATA_FORMATS]
        if not data:
            return None
        index = [f for f in files if f.format in INDEX_FORMATS]
        details = {key: row.get(key) for key in ("study_accession", "scientific_name", "tax_id", "analysis_title")}
        return Item(self.name, row["analysis_accession"], self.kind, row.get("analysis_title", ""), tuple(data + index), details=details)
