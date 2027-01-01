from ..accessions import VARIANTS, matches, refuse_unless_accepted
from ..errors import SourceError, UsageError
from ..http import hosts_for
from ..model import Item, Kind, SourceAnswer
from .ena import PORTAL, count, remote_files, search, search_counted

MAX_ANALYSES = 100_000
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
        self.hosts = hosts_for(["ebi.ac.uk"], portal)

    def accepts(self, accession):
        return matches(VARIANTS, accession)

    def find(self, query, client, limit):
        refuse_unless_accepted(self, query.accession)
        if query.accession and query.accession.startswith("ERZ"):
            text = f'analysis_accession="{query.accession}"'
            return self._answer(search(client, self.portal, "analysis", text, FIELDS), limit, exact=True)
        if query.accession:
            text = f'study_accession="{query.accession}" AND {VARIATION}'
        else:
            text = f"tax_tree({query.organism.taxonomy_id}) AND {VARIATION}"
        expected = count(client, self.portal, "analysis", text)
        if expected == 0:
            return SourceAnswer([], 0)
        if expected > MAX_ANALYSES:
            raise UsageError(f"{expected:,} variant analyses match. The limit is {MAX_ANALYSES:,}. Give a narrower taxon or a study accession.")
        return self._answer(search_counted(client, self.portal, "analysis", text, FIELDS, expected), limit)

    def _answer(self, rows, limit, exact=False):
        items, notes = [], []
        for row in rows:
            try:
                item = self._item(row)
            except SourceError as error:
                if exact:
                    raise
                notes.append(f"{row.get('analysis_accession')} is left out: {error}")
                continue
            if item:
                items.append(item)
        items.sort(key=lambda item: item.accession)
        return SourceAnswer(items[:limit], len(items), notes)

    def _item(self, row):
        files = remote_files(row, "submitted_ftp", "submitted_bytes", "submitted_md5")
        data = [f for f in files if f.format in DATA_FORMATS]
        if not data:
            return None
        index = [f for f in files if f.format in INDEX_FORMATS]
        details = {key: row.get(key) for key in ("study_accession", "scientific_name", "tax_id", "analysis_title")}
        return Item(self.name, row["analysis_accession"], self.kind, row.get("analysis_title", ""), tuple(data + index), details=details)
