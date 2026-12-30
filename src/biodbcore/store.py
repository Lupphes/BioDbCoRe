import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .download import download_held, format_bytes, gzip_is_valid, held, md5_of

RECORD_SUFFIX = ".biodbcore.json"

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class FileOutcome:
    path: Path
    status: str
    record: dict

    def to_dict(self):
        return {"path": str(self.path), "status": self.status, "record": self.record}


def record_path(final):
    return final.with_name(final.name + RECORD_SUFFIX)


def read_record(final):
    try:
        record = json.loads(record_path(final).read_text())
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def write_record(final, record):
    target = record_path(final)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(json.dumps(record, indent=2) + "\n")
    os.replace(temporary, target)


def fetch_file(client, item, remote, final, max_bytes=None, query=None, progress=None):
    with held(final):
        if final.exists():
            record = read_record(final)
            if record_matches(record, remote, final):
                if _md5_unchanged(record, remote, final):
                    return FileOutcome(final, "present", record)
                log.info(
                    "%s changed on disk: its MD5 is not %s. Downloading it again.", remote.name, _expected_md5(record, remote)
                )
            else:
                check, digest = _check_existing(remote, final)
                if check:
                    record = _record(item, remote, final.stat().st_size, digest, check, query)
                    write_record(final, record)
                    return FileOutcome(final, "checked", record)
        size = format_bytes(remote.bytes) if remote.bytes is not None else "unknown size"
        log.info("Downloading %s (%s)", remote.name, size)
        result = download_held(client, remote, final, max_bytes=max_bytes, progress=progress)
        record = _record(item, remote, result.bytes, result.md5_actual, result.check, query)
        write_record(final, record)
        return FileOutcome(final, "downloaded", record)


def present_record(remote, final):
    if not final.exists():
        return None
    record = read_record(final)
    if not record_matches(record, remote, final):
        return None
    return record if _md5_unchanged(record, remote, final) else None


def _md5_unchanged(record, remote, final):
    expected = _expected_md5(record, remote)
    return not expected or md5_of(final) == expected


def _expected_md5(record, remote):
    return (remote.md5 or record.get("md5_actual") or "").lower()


def record_matches(record, remote, final):
    if not record or record.get("url") != remote.url or "check" not in record:
        return False
    size = final.stat().st_size
    if record.get("bytes") != size or remote.bytes not in (None, size):
        return False
    return remote.md5 is None or str(record.get("md5_actual", "")).lower() == remote.md5.lower()


def _check_existing(remote, final):
    size = final.stat().st_size
    if remote.bytes is not None and size != remote.bytes:
        return None, None
    if remote.md5:
        digest = md5_of(final)
        return ("md5", digest) if digest == remote.md5.lower() else (None, None)
    if remote.bytes is None:
        return None, None
    if remote.name.endswith(".gz"):
        return ("gzip", md5_of(final)) if gzip_is_valid(final) else (None, None)
    return "size", md5_of(final)


def _record(item, remote, size, digest, check, query):
    return {
        "item": item.id,
        "source": item.source,
        "accession": item.accession,
        "url": remote.url,
        "bytes": size,
        "md5_expected": remote.md5,
        "md5_actual": digest,
        "check": check,
        "checksum": "md5 from source" if remote.md5 else "none from source",
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "biodbcore_version": __version__,
        "query": query,
    }
