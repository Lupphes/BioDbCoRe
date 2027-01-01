import json
import math
import os
import re
from decimal import Decimal
from dataclasses import dataclass, field
from pathlib import Path

from . import registry
from .accessions import unknown
from .download import format_bytes
from .errors import SizeLimitError, SourceError, UsageError
from .http import Client, address_allowed
from .model import Kind, Query
from .organism import AmbiguousOrganism, Resolver
from .store import RECORD_SUFFIX, FileOutcome, fetch_file, present_record

DEFAULT_MAX_RESULTS = 10
DEFAULT_MAX_BYTES = 2 * 10**9
TEXT_LIMIT = 200
FIXED_LIMIT_HINT = "Only the user can raise the limit, with the setting BIODBCORE_MAX_BYTES."
READ_FILTERS = {
    "include_subtaxa": ((bool,), "true or false"),
    "instrument_platform": ((str,), "text"),
    "library_strategy": ((str,), "text"),
    "minimum_coverage": ((int, float), "a number"),
    "maximum_coverage": ((int, float), "a number"),
    "genome_size_ungapped": ((int,), "a whole number"),
}
UNITS = {"": 1, "B": 1, "KB": 10**3, "MB": 10**6, "GB": 10**9, "TB": 10**12}
UNREADABLE = (KeyError, IndexError, TypeError, ValueError, AttributeError, OverflowError)
MAX_NAME = 200
MAX_ADDRESS = 2000
COMPANIONS = (".part", ".lock", RECORD_SUFFIX, RECORD_SUFFIX + ".tmp")


@dataclass
class FindResult:
    kind: str | None
    organism: object = None
    accession: str | None = None
    items: list = field(default_factory=list)
    total: int = 0
    searched: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    candidates: list = field(default_factory=list)
    message: str = ""

    def to_dict(self):
        organism = self.organism
        return {
            "kind": self.kind,
            "organism": vars(organism) if organism else None,
            "accession": self.accession,
            "total": self.total,
            "items": [item.to_dict() for item in self.items],
            "searched": self.searched,
            "warnings": self.warnings,
            "notes": self.notes,
            "candidates": [vars(c) for c in self.candidates],
            "message": self.message,
        }


@dataclass
class FetchResult:
    item: object
    files: list

    def to_dict(self):
        return {"item": self.item.to_dict(), "files": [outcome.to_dict() for outcome in self.files]}


def find(
    kind=None,
    organism=None,
    taxonomy_id=None,
    accession=None,
    filters=None,
    max_results=DEFAULT_MAX_RESULTS,
    *,
    client=None,
    sources=None,
    resolver=None,
):
    client = client or Client()
    available = _sources(sources)
    if sum(value is not None for value in (organism, taxonomy_id, accession)) != 1:
        raise UsageError("Give one of organism, taxonomy id or accession.")
    if isinstance(max_results, bool) or not isinstance(max_results, int) or max_results < 1:
        raise UsageError("max_results must be a whole number of 1 or more.")
    if taxonomy_id is not None and (isinstance(taxonomy_id, bool) or not isinstance(taxonomy_id, int) or taxonomy_id < 1):
        raise UsageError(f"The taxonomy id must be a whole number of 1 or more, not {taxonomy_id!r}.")
    if filters and (accession is not None or str(kind) != Kind.READS):
        raise UsageError(f"Read filters apply only to reads found by organism or taxonomy id: {', '.join(sorted(filters))}.")
    _check_read_filters(filters or {})
    if accession is not None:
        return _find_accession(accession.strip(), kind, available, client, max_results)
    if kind is None:
        raise UsageError("Give the kind of data: " + ", ".join(k.value for k in Kind) + ".")
    kind = _kind(kind)
    serving = sorted((s for s in available if s.kind == kind), key=lambda s: s.name)
    if not serving:
        raise UsageError(f"No installed source serves the kind {kind}.")
    try:
        found = (resolver or Resolver()).resolve(client, organism=organism, taxonomy_id=taxonomy_id)
    except AmbiguousOrganism as error:
        return FindResult(str(kind), candidates=error.candidates, message=str(error))
    except UNREADABLE as error:
        raise SourceError(f"NCBI Datasets gave a taxonomy answer that BioDbCoRe cannot read ({type(error).__name__}).") from error
    result = FindResult(str(kind), organism=found, searched=[s.name for s in serving])
    query = Query(kind=kind, organism=found, filters=dict(filters or {}))
    checked = 0
    for source in serving:
        try:
            answer = _ask(source, query, client, max_results)
        except SourceError as error:
            result.warnings.append(f"{source.name} failed: {error}")
            continue
        result.items.extend(answer.items)
        result.total += answer.total
        checked += answer.total if answer.checked is None else answer.checked
        result.notes.extend(answer.notes)
    if len(result.warnings) == len(serving):
        raise SourceError("\n".join(result.warnings))
    result.items = result.items[:max_results]
    names = ", ".join(result.searched)
    if result.total == 0:
        result.message = f"No {kind} found for {found} in {names}."
    elif not result.items:
        part = f"the {result.total:,}" if checked >= result.total else f"the first {checked:,} of {result.total:,}"
        result.message = f"None of {part} {kind} found for {found} in {names} can be fetched."
    return result


def _check_read_filters(filters):
    for name, value in filters.items():
        if name not in READ_FILTERS:
            raise UsageError(f"Unknown read filter: {name}. Valid names: {', '.join(sorted(READ_FILTERS))}.")
        types, wanted = READ_FILTERS[name]
        if isinstance(value, bool) != (types == (bool,)) or not isinstance(value, types):
            raise UsageError(f"The read filter {name} must be {wanted}, not {json.dumps(value)}.")
        if isinstance(value, str) and not value.strip():
            raise UsageError(f"The read filter {name} is empty.")


def _find_accession(accession, kind, available, client, max_results):
    order = list(Kind)
    accepting = sorted(
        (s for s in available if s.accepts(accession)),
        key=lambda s: (order.index(s.kind) if s.kind in order else len(order), s.name),
    )
    if not accepting:
        raise unknown(accession, available)
    asked = accepting if kind is None else [s for s in accepting if s.kind == str(kind)]
    if not asked:
        kinds = " or ".join(dict.fromkeys(str(s.kind) for s in accepting))
        raise UsageError(f"{accession} is {kinds} data, not {kind}.")
    kinds = {str(s.kind) for s in asked}
    result = FindResult(kinds.pop() if len(kinds) == 1 else None, accession=accession, searched=[s.name for s in asked])
    for source in asked:
        try:
            answer = _ask(source, Query(kind=source.kind, accession=accession), client, max_results)
        except SourceError as error:
            result.warnings.append(f"{source.name} failed: {error}")
            continue
        result.items.extend(answer.items)
        result.total += answer.total
        result.notes.extend(answer.notes)
    if len(result.warnings) == len(asked):
        raise SourceError("\n".join(result.warnings))
    result.items = result.items[:max_results]
    if not result.items:
        result.message = f"Nothing found for {accession} in {', '.join(result.searched)}."
    return result


def fetch(item, outdir=None, max_bytes=None, *, subfolder=None, fixed_limit=False, progress=None, client=None, sources=None):
    folder = data_folder(outdir, subfolder)
    if any(part.casefold().endswith(".blastdb") for part in Path(folder).resolve().parts):
        raise UsageError(f"Refused: {folder} is in a BLAST database folder (*.blastdb).")
    limit = None if max_bytes is None else parse_size(max_bytes)
    if limit is None or fixed_limit:
        setting = parse_size(os.environ.get("BIODBCORE_MAX_BYTES", DEFAULT_MAX_BYTES))
        limit = setting if limit is None else min(limit, setting)
    client = client or Client()
    found = resolve_item(item, _sources(sources), client)
    if not found.files:
        raise SourceError(f"{found.source} gives no files for {found.accession}.")
    target = folder / str(found.kind) / found.accession
    for remote in found.files:
        final = Path(os.path.normpath(target / remote.name))
        if final.parent != Path(os.path.normpath(target)) or not final.is_relative_to(os.path.normpath(folder)):
            raise SourceError(f"{found.source} gave the file name {_shown(remote.name)}, which is a path outside the data folder.")
    present = {f.name: present_record(f, target / f.name) for f in found.files}
    pending = [f for f in found.files if present[f.name] is None]
    known = sum(f.bytes for f in pending if f.bytes is not None)
    if known > limit:
        raise UsageError(
            f"Refused: {found.accession} has {len(pending)} file{'' if len(pending) == 1 else 's'}, {format_bytes(known)} in total. "
            f"The limit is {format_bytes(limit)}.\n"
            + (FIXED_LIMIT_HINT if fixed_limit else f"To fetch it, add --max_bytes {_suggest(known)}.")
        )
    outcomes = []
    spare = limit - known
    whole = None if any(f.bytes is None for f in pending) else known
    finished = 0
    for remote in found.files:
        if present[remote.name] is not None:
            outcomes.append(FileOutcome(target / remote.name, "present", present[remote.name]))
            continue
        try:
            outcome = fetch_file(
                client,
                found,
                remote,
                target / remote.name,
                max_bytes=spare,
                query={"item": found.id},
                progress=_over_item(progress, finished, whole),
            )
        except SizeLimitError as error:
            if fixed_limit:
                raise SizeLimitError(f"{error}\n{FIXED_LIMIT_HINT}") from error
            raise
        finished += outcome.record["bytes"]
        if remote.bytes is None and outcome.status == "downloaded":
            spare -= outcome.record["bytes"]
        elif remote.bytes is not None and outcome.status != "downloaded":
            spare += remote.bytes
        outcomes.append(outcome)
    return FetchResult(found, outcomes)


def _over_item(progress, finished, whole):
    if progress is None:
        return None
    return lambda name, done, total: progress(name, finished + done, whole)


def data_folder(outdir=None, subfolder=None):
    folder = outdir or os.environ.get("BIODBCORE_DATA_DIR")
    if not folder:
        raise UsageError("No data folder. Add --outdir or set BIODBCORE_DATA_DIR.")
    folder = Path(folder)
    if not subfolder:
        return folder
    if "\0" in os.fspath(subfolder):
        raise UsageError("Refused: the subfolder has a NUL character.")
    target = (folder / subfolder).resolve()
    if not target.is_relative_to(folder.resolve()):
        raise UsageError(f"Refused: {subfolder} is a path outside the data folder.")
    return target


def resolve_item(item, available, client):
    source_name, separator, accession = item.partition(":")
    if not separator or not accession:
        raise UsageError(f"Invalid item: {item}. Use the form source:accession, as find shows it.")
    by_name = {s.name: s for s in available}
    if source_name not in by_name:
        raise UsageError(f"Unknown source: {source_name}. Installed: {', '.join(sorted(by_name))}.")
    source = by_name[source_name]
    if not source.accepts(accession):
        raise UsageError(f"Invalid item: {item}. {accession!r} is not an accession of {source_name}.")
    answer = _ask(source, Query(kind=source.kind, accession=accession), client, 1)
    for candidate in answer.items:
        if candidate.accession == accession:
            return candidate
    raise UsageError(f"Unknown item: {item}." + "".join(f" {note[:TEXT_LIMIT]}" for note in answer.notes))


def _ask(source, query, client, limit):
    try:
        answer = source.find(query, client, limit)
        if isinstance(answer.total, bool) or not isinstance(answer.total, int) or answer.total < 0:
            raise SourceError(f"{source.name} gave the total {_shown(answer.total)}, which is not a count.")
        if not isinstance(answer.notes, list) or not all(isinstance(note, str) for note in answer.notes):
            raise SourceError(f"{source.name} gave notes that are not a list of texts.")
        checked = answer.checked
        if checked is not None and (isinstance(checked, bool) or not isinstance(checked, int) or not 0 <= checked <= answer.total):
            raise SourceError(f"{source.name} gave the checked count {_shown(checked)} for a total of {answer.total}, which is not a count from 0 to the total.")
        for found in answer.items:
            _check_item(source, found)
    except UNREADABLE as error:
        raise SourceError(f"{source.name} gave an answer that BioDbCoRe cannot read ({type(error).__name__}).") from error
    return answer


def _check_item(source, found):
    if not (isinstance(found.accession, str) and safe_name(found.accession) and source.accepts(found.accession)):
        raise SourceError(f"{source.name} gave the accession {_shown(found.accession)}, which is not one of its accessions.")
    hosts = getattr(source, "hosts", None)
    for remote in found.files:
        if not safe_name(remote.name):
            raise SourceError(f"{source.name} gave the file name {_shown(remote.name)} for {found.accession}, which is not a safe file name.")
        if not isinstance(remote.url, str) or len(remote.url) > MAX_ADDRESS or (hosts is not None and not address_allowed(remote.url, hosts)):
            raise SourceError(f"{source.name} gave the address {_shown(remote.url)} for {found.accession}, which is not an https address of {source.name}.")
        if remote.bytes is not None and (isinstance(remote.bytes, bool) or not isinstance(remote.bytes, int) or remote.bytes < 0):
            raise SourceError(f"{source.name} gave the size {_shown(remote.bytes)} for {remote.name}, which is not a number of bytes.")
        if remote.name.casefold().endswith(COMPANIONS):
            raise SourceError(f"{source.name} gave the file name {_shown(remote.name)} for {found.accession}, which ends like a file that BioDbCoRe keeps beside a download.")
    taken = {}
    for remote in found.files:
        place = remote.name.casefold()
        if place in taken:
            raise SourceError(
                f"{source.name} gave the file names {_shown(taken[place])} and {_shown(remote.name)} for {found.accession}, "
                "which take the same place in the data folder."
            )
        taken[place] = remote.name


def safe_name(name):
    return (
        isinstance(name, str)
        and 0 < len(name) <= MAX_NAME
        and name not in (".", "..")
        and not name.startswith(".")
        and not any(c in "/\\" or ord(c) < 32 or ord(c) == 127 for c in name)
    )


def _shown(value):
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def list_sources(sources=None):
    return [{"name": s.name, "kind": str(s.kind)} for s in sorted(_sources(sources), key=lambda s: s.name)]


def parse_size(value):
    if isinstance(value, bool):
        raise UsageError(f"Invalid size: {value}. Use bytes or a unit, for example 500MB or 2GB.")
    if isinstance(value, int):
        if value < 0:
            raise UsageError(f"Invalid size: {value}. A size is 0 or more.")
        return value
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([kKmMgGtT]?[bB]?)\s*", str(value))
    if not match or match.group(2).upper() not in UNITS:
        raise UsageError(f"Invalid size: {value}. Use bytes or a unit, for example 500MB or 2GB.")
    return int(Decimal(match.group(1)) * UNITS[match.group(2).upper()])


def _suggest(size):
    for unit, factor in (("GB", 10**9), ("MB", 10**6), ("kB", 10**3)):
        if size >= factor:
            return f"{math.ceil(size / factor)}{unit}"
    return str(size)


def _kind(value):
    try:
        return Kind(value)
    except ValueError:
        raise UsageError(f"Unknown kind: {value}. Valid kinds: {', '.join(k.value for k in Kind)}.") from None


def _sources(sources):
    if sources is None:
        return list(registry.sources().values())
    return list(sources.values()) if isinstance(sources, dict) else list(sources)
