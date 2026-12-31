import json
import logging
import math
from decimal import Decimal
from importlib.resources import files

from ..accessions import RUN, matches, refuse_unless_accepted
from ..errors import SourceError, UsageError
from ..http import hosts_for
from ..model import Item, Kind, SourceAnswer
from .ena import PORTAL, count, remote_files, search, search_counted

log = logging.getLogger(__name__)

DETAIL_BATCH = 50
MAX_CHECKED = 1000
MAX_NOTES = 10
PROGRESS_FROM = 10_000
MAX_RUNS = 500_000
RANK_FIELDS = ("run_accession", "library_strategy", "instrument_platform", "base_count")
FIELDS = (
    "run_accession",
    "fastq_ftp",
    "fastq_bytes",
    "fastq_md5",
    "scientific_name",
    "instrument_platform",
    "instrument_model",
    "library_strategy",
    "library_layout",
    "base_count",
    "read_count",
    "study_accession",
)
STRATEGY_RANK = {"WGS": 0, "Synthetic-Long-Read": 1, "Hi-C": 2}
PLATFORM_RANK = {"PACBIO_SMRT": 0, "ILLUMINA": 1}
SHORT_PLATFORMS = {
    "PACBIO": "PACBIO_SMRT",
    "NANOPORE": "OXFORD_NANOPORE",
    "IONTORRENT": "ION_TORRENT",
    "454": "LS454",
    "SOLID": "ABI_SOLID",
}


def vocabulary():
    return json.loads(files("biodbcore").joinpath("data/ena_vocab.json").read_text())


class EnaReads:
    name = "ena-reads"
    kind = Kind.READS

    def __init__(self, portal=PORTAL):
        self.portal = portal
        self.hosts = hosts_for(["ebi.ac.uk"], portal)

    def accepts(self, accession):
        return matches(RUN, accession)

    def find(self, query, client, limit):
        refuse_unless_accepted(self, query.accession)
        if query.accession:
            found = search(client, self.portal, "read_run", f'run_accession="{query.accession}"', FIELDS)
            items, notes = self._with_files([self._item(row) for row in found])
            return SourceAnswer(items, len(items), notes)
        text = self.query_text(query.organism.taxonomy_id, query.filters)
        total = count(client, self.portal, "read_run", text)
        if total > MAX_RUNS:
            raise UsageError(
                f"{total:,} runs match. The limit is {MAX_RUNS:,}. "
                "Add filters, for example --library_strategy or --instrument_platform."
            )
        if total == 0:
            return SourceAnswer([], 0)
        if total >= PROGRESS_FROM:
            log.info("Ranking %s runs from ENA. A long list can take minutes.", f"{total:,}")
        ranked = sorted(search_counted(client, self.portal, "read_run", text, RANK_FIELDS, total), key=rank_key)
        items, notes, without, checked = [], [], [], 0
        while len(items) < limit and checked < min(len(ranked), MAX_CHECKED):
            batch = [row["run_accession"] for row in ranked[checked : checked + DETAIL_BATCH]]
            checked += len(batch)
            wanted = " OR ".join(f'run_accession="{accession}"' for accession in batch)
            rows = {row["run_accession"]: row for row in search(client, self.portal, "read_run", wanted, FIELDS)}
            for accession in batch:
                if len(items) == limit:
                    break
                try:
                    if accession not in rows:
                        raise SourceError("ENA gave no details for it.")
                    item = self._item(rows[accession])
                except SourceError as error:
                    notes.append(f"{accession} is left out: {error}")
                    continue
                if not item.files:
                    without.append(item)
                else:
                    items.append(item)
        if len(notes) > MAX_NOTES:
            notes = notes[:MAX_NOTES] + [f"{len(notes) - MAX_NOTES:,} more runs are left out for one of the reasons above."]
        notes += self._with_files(without)[1]
        if len(items) < limit and checked < len(ranked):
            notes.append(f"Checked the first {checked:,} of {len(ranked):,} runs for FASTQ files.")
        return SourceAnswer(items, len(ranked), notes, checked)

    def _with_files(self, items):
        without = [item for item in items if not item.files]
        if len(without) > MAX_NOTES:
            notes = [f"{len(without):,} runs are left out: ENA lists no FASTQ files for them."]
        else:
            notes = [f"{item.accession} is left out: ENA lists no FASTQ files for it." for item in without]
        return [item for item in items if item.files], notes

    def query_text(self, taxonomy_id, filters):
        parts = [f"tax_tree({taxonomy_id})" if filters.get("include_subtaxa") else f"tax_eq({taxonomy_id})"]
        vocab = vocabulary()
        platform = filters.get("instrument_platform")
        if platform:
            parts.append(f'instrument_platform="{_valid(platform, vocab["instrument_platform"], "instrument platform", SHORT_PLATFORMS)}"')
        strategy = filters.get("library_strategy")
        if strategy:
            parts.append(f'library_strategy="{_valid(strategy, vocab["library_strategy"], "library strategy", {})}"')
        low, high = filters.get("minimum_coverage"), filters.get("maximum_coverage")
        if low is not None or high is not None:
            size = filters.get("genome_size_ungapped")
            if not size:
                raise UsageError("A coverage filter needs the genome size. Add --genome_size_ungapped <bases>.")
            if size < 1:
                raise UsageError(f"The genome size must be 1 base or more: {size}.")
            if low is not None and high is not None and low > high:
                raise UsageError(f"The minimum coverage {low} is above the maximum {high}.")
            for value in (low, high):
                if value is not None and not (math.isfinite(value) and value >= 0 and math.isfinite(value * size)):
                    raise UsageError(f"Coverage must be a number of 0 or more: {value}.")
            if low is not None:
                parts.append(f"base_count>={math.ceil(Decimal(str(low)) * size)}")
            if high is not None:
                parts.append(f"base_count<={math.floor(Decimal(str(high)) * size)}")
        return " AND ".join(parts)

    def _item(self, row):
        details = {key: row.get(key) for key in FIELDS if key not in ("fastq_ftp", "fastq_bytes", "fastq_md5")}
        for key in ("base_count", "read_count"):
            details[key] = int(details[key]) if (details.get(key) or "").isdigit() else None
        title = ", ".join(v for v in (row.get("scientific_name"), row.get("instrument_model"), row.get("library_strategy")) if v)
        files = tuple(remote_files(row, "fastq_ftp", "fastq_bytes", "fastq_md5"))
        return Item(self.name, row["run_accession"], self.kind, title, files, label=row.get("instrument_platform", ""), details=details)


def rank_key(row):
    base_count = row.get("base_count") or ""
    return (
        STRATEGY_RANK.get(row.get("library_strategy"), len(STRATEGY_RANK)),
        PLATFORM_RANK.get(row.get("instrument_platform"), len(PLATFORM_RANK)),
        -int(base_count) if base_count.isdigit() else 0,
        row["run_accession"],
    )


def _valid(value, allowed, label, short):
    wanted = value.strip().upper()
    wanted = short.get(wanted, wanted)
    by_upper = {name.upper(): name for name in allowed}
    if wanted in by_upper:
        return by_upper[wanted]
    raise UsageError(f"Unknown {label}: {value}. Valid names: {', '.join(sorted(allowed))}.")
