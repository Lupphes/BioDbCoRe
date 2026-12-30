from . import core, registry
from .errors import FetchError, UsageError, write_failure

FIND_DESCRIPTION = (
    "Find biological data files (genome, reads, variants) for an organism or an accession. "
    "Returns items with source, size, format and checksum. Downloads nothing."
)
FETCH_DESCRIPTION = (
    "Download the files of one item from find_data into the data folder. "
    "Resumes partial files and checks checksums. Refuses files above max_bytes. Returns paths, not file content."
)
SOURCES_DESCRIPTION = "List the data sources and tools that are installed, with the kinds each one serves."
TEXT_LIMIT = 200


def find_data(kind=None, organism=None, taxonomy_id=None, accession=None, filters=None, max_results=None, **context):
    result = core.find(
        kind=kind,
        organism=organism,
        taxonomy_id=taxonomy_id,
        accession=accession,
        filters=filters,
        max_results=core.DEFAULT_MAX_RESULTS if max_results is None else max_results,
        **context,
    )
    if result.message:
        raise UsageError("\n".join([*(f"Warning: {warning}" for warning in result.warnings), result.message]))
    data = result.to_dict()
    data["items"] = [_clip_item(item) for item in data["items"]]
    return data


def fetch_data(item, subfolder=None, max_bytes=None, progress=None, **context):
    try:
        result = core.fetch(item, max_bytes=max_bytes, subfolder=subfolder, progress=progress, **context)
    except OSError as error:
        raise FetchError(write_failure(error)) from error
    data = result.to_dict()
    data["item"] = _clip_item(data["item"])
    return data


def list_sources(sources=None):
    return {"sources": core.list_sources(sources), "tools": sorted(registry.tools())}


def _clip_item(item):
    item["title"] = _clip(item["title"])
    item["label"] = _clip(item["label"])
    item["details"] = {key: _clip(value) for key, value in item["details"].items()}
    return item


def _clip(value):
    return value[:TEXT_LIMIT] if isinstance(value, str) else value
