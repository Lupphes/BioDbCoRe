from urllib.parse import quote

from ..errors import SourceError
from ..model import RemoteFile

PORTAL = "https://www.ebi.ac.uk/ena/portal/api"


def count(client, portal, result, query):
    response = client.get(f"{portal}/count", params={"result": result, "query": query})
    _raise_for(response, query)
    lines = _lines(response)
    if not lines or not lines[-1].strip().isdigit():
        raise SourceError(f"ENA did not answer with a number for the query {query}.")
    return int(lines[-1].strip())


def search(client, portal, result, query, fields, limit=0):
    params = {"result": result, "query": query, "fields": ",".join(fields), "limit": limit}
    response = client.get(f"{portal}/search", params=params)
    if response.status_code == 204:
        return []
    _raise_for(response, query)
    lines = _lines(response)
    if not lines:
        return []
    header = lines[0].split("\t")
    if not set(fields) <= set(header):
        raise SourceError(f"ENA did not answer with a table of {', '.join(fields)} for the query {query}.")
    rows = []
    for line in lines[1:]:
        cells = line.split("\t")
        if len(cells) != len(header):
            raise SourceError(f"ENA gave a row of {len(cells)} cells for {len(header)} fields for the query {query}: {cells[0][:80]!r}.")
        rows.append(dict(zip(header, cells)))
    return rows


def _lines(response):
    response.encoding = "utf-8"
    return [line.removesuffix("\r") for line in response.text.split("\n") if line.strip()]


def search_counted(client, portal, result, query, fields, expected):
    for _ in range(2):
        rows = search(client, portal, result, query, fields)
        if len(rows) >= expected:
            return rows
    raise SourceError(f"ENA returned {len(rows):,} of {expected:,} rows for the query {query}. Try again later.")


def remote_files(row, url_field, bytes_field, md5_field):
    urls = _split(row.get(url_field))
    sizes = _split(row.get(bytes_field))
    digests = _split(row.get(md5_field))
    if any(values and len(values) != len(urls) for values in (sizes, digests)):
        raise SourceError(
            f"ENA lists {len(urls)} files with {len(sizes)} sizes and {len(digests)} MD5 values: {row.get(url_field)}."
        )
    files = []
    for index, path in enumerate(urls):
        url = path if path.startswith(("http://", "https://")) else f"https://{quote(path, safe='/')}"
        name = path.rsplit("/", 1)[-1]
        size = sizes[index] if index < len(sizes) else ""
        md5 = digests[index] if index < len(digests) else ""
        if size and not (size.isascii() and size.isdecimal()):
            raise SourceError(f"ENA gave the size {size[:80]!r} for {name}, which is not a number of bytes.")
        files.append(RemoteFile(url, name, int(size) if size else None, md5 or None, _format(name)))
    return files


def _format(name):
    for suffix in (".fastq.gz", ".vcf.gz", ".vcf.bgz", ".vcf", ".bcf", ".tbi", ".csi"):
        if name.endswith(suffix):
            return suffix[1:]
    return name.rsplit(".", 1)[-1]


def _split(value):
    return [part for part in (value or "").split(";")] if value else []


def _raise_for(response, query):
    if response.status_code != 200:
        raise SourceError(f"ENA answered HTTP {response.status_code} for the query {query}: {response.text[:200]}")
