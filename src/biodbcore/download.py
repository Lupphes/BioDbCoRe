import gzip
import hashlib
import os
import zlib
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import requests
import urllib3
from filelock import FileLock, Timeout

from .errors import FetchError, SizeLimitError, SourceError
from .http import RETRIES

CHUNK_SIZE = 1 << 16
GZIP_MAGIC = b"\x1f\x8b"
HTML_PEEK = 512


@dataclass(frozen=True)
class FileResult:
    path: Path
    bytes: int
    md5_actual: str
    check: str


def part_path(final):
    return final.with_name(final.name + ".part")


def lock_for(final):
    return FileLock(str(final.with_name(final.name + ".lock")), timeout=0)


@contextmanager
def held(final):
    final.parent.mkdir(parents=True, exist_ok=True)
    lock = lock_for(final)
    try:
        lock.acquire()
    except Timeout:
        raise FetchError(f"{final.name} is already downloading in another process.") from None
    try:
        yield
    finally:
        lock.release()


def download(client, remote, final, max_bytes=None, progress=None):
    with held(final):
        return download_held(client, remote, final, max_bytes, progress)


def download_held(client, remote, final, max_bytes=None, progress=None):
    part = part_path(final)
    digest, size = _transfer_with_resume(client, remote, part, max_bytes, progress)
    check = verify(remote, part, size, digest)
    os.replace(part, final)
    return FileResult(final, size, digest, check)


def _transfer_with_resume(client, remote, part, max_bytes, progress):
    known = {}
    for attempt in range(RETRIES + 1):
        try:
            return _transfer(client, remote, part, max_bytes, progress, known)
        except requests.RequestException as error:
            failure = type(error).__name__
            if attempt < RETRIES:
                client.sleep(2**attempt)
    done = part.stat().st_size if part.exists() else 0
    total = f" of {format_bytes(remote.bytes)}" if remote.bytes is not None else ""
    raise FetchError(
        f"The download of {remote.name} stopped at {format_bytes(done)}{total} after {RETRIES + 1} tries "
        f"({failure}). Run fetch again to {'continue' if remote.md5 else 'start it again'}."
    )


def _transfer(client, remote, part, max_bytes, progress, known):
    digest = hashlib.md5()
    if not remote.md5:
        part.unlink(missing_ok=True)
    offset = part.stat().st_size if part.exists() else 0
    if remote.bytes is None and max_bytes is not None and offset > max_bytes:
        part.unlink()
        raise _over_limit(remote, max_bytes)
    if offset:
        _hash_file(part, digest)
    headers = {"Accept-Encoding": remote.encoding} | ({"Range": f"bytes={offset}-"} if offset else {})
    try:
        response = client.get(remote.url, headers=headers, stream=True)
    except SourceError as error:
        raise FetchError(str(error)) from None
    with response:
        if response.status_code == 416 and offset:
            if remote.bytes == offset:
                return digest.hexdigest(), offset
            return _start_again(client, remote, part, max_bytes, progress, known)
        if response.status_code != 200 and not (response.status_code == 206 and offset):
            raise FetchError(f"{remote.url} answered HTTP {response.status_code}.")
        if response.headers.get("Content-Type", "").lower().startswith("text/html"):
            raise FetchError(f"{remote.url} answered with an HTML page, not the file {remote.name}.")
        if response.status_code == 206:
            if not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                return _start_again(client, remote, part, max_bytes, progress, known)
            mode = "ab"
            announced = response.headers["Content-Range"].rpartition("/")[2]
            total = int(announced) if announced.isdigit() else known.get("total")
            if known.get("total", total) != total:
                return _start_again(client, remote, part, max_bytes, progress, known)
        else:
            mode, offset, digest = "wb", 0, hashlib.md5()
            length = response.headers.get("Content-Length", "")
            total = int(length) if length.isdigit() else None
        if total is not None:
            known["total"] = total
        size = offset
        with open(part, mode) as out:
            for chunk in _chunks_as_sent(response):
                size += len(chunk)
                if remote.bytes is not None and size > remote.bytes:
                    out.close()
                    part.unlink()
                    raise FetchError(
                        f"Size mismatch for {remote.name}: expected {remote.bytes} bytes, got more. "
                        "The partial file is deleted."
                    )
                if remote.bytes is None and max_bytes is not None and size > max_bytes:
                    out.close()
                    part.unlink()
                    raise _over_limit(remote, max_bytes)
                out.write(chunk)
                digest.update(chunk)
                if progress:
                    progress(remote.name, size, remote.bytes)
    if total is not None and size != total:
        then = "The partial file stays, and the next fetch resumes it." if remote.md5 else "The next fetch starts it again."
        raise FetchError(f"{remote.name} ended at {size} of {total} bytes. {then}")
    return digest.hexdigest(), size


def _over_limit(remote, max_bytes):
    return SizeLimitError(
        f"{remote.name} passed the size limit of {format_bytes(max_bytes)} during download. The partial file is deleted."
    )


def _chunks_as_sent(response):
    try:
        yield from response.raw.stream(CHUNK_SIZE, decode_content=False)
    except urllib3.exceptions.ProtocolError as error:
        raise requests.exceptions.ChunkedEncodingError(error) from error
    except urllib3.exceptions.ReadTimeoutError as error:
        raise requests.exceptions.ConnectionError(error) from error
    except urllib3.exceptions.SSLError as error:
        raise requests.exceptions.SSLError(error) from error


def _start_again(client, remote, part, max_bytes, progress, known):
    part.unlink()
    known.clear()
    return _transfer(client, remote, part, max_bytes, progress, known)


def verify(remote, path, size, digest):
    if remote.bytes is not None and size != remote.bytes:
        _discard(path)
        raise FetchError(
            f"Size mismatch for {remote.name}: expected {remote.bytes} bytes, got {size}. The partial file is deleted."
        )
    if remote.md5:
        if digest != remote.md5.lower():
            _discard(path)
            raise FetchError(
                f"Checksum mismatch for {remote.name}: expected {remote.md5}, got {digest}. The partial file is deleted."
            )
        return "md5"
    if remote.name.endswith(".gz"):
        if not gzip_is_valid(path):
            _discard(path)
            raise FetchError(f"{remote.name} is not a valid gzip file. The partial file is deleted.")
        _refuse_html(remote, path, gzip.open)
        return "gzip"
    _refuse_html(remote, path, open)
    return "size" if remote.bytes is not None else "none"


def _refuse_html(remote, path, opener):
    with opener(path, "rb") as stream:
        start = stream.read(HTML_PEEK).lstrip().lower()
    if start.startswith((b"<!doctype html", b"<html")):
        _discard(path)
        raise FetchError(f"{remote.name} is an HTML page, not the file. The partial file is deleted.")


def gzip_is_valid(path):
    with open(path, "rb") as stream:
        if stream.read(2) != GZIP_MAGIC:
            return False
    try:
        with gzip.open(path, "rb") as stream:
            while stream.read(CHUNK_SIZE):
                pass
    except (OSError, EOFError, zlib.error):
        return False
    return True


def md5_of(path):
    return _hash_file(path, hashlib.md5()).hexdigest()


def _hash_file(path, digest):
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest


def _discard(path):
    Path(path).unlink(missing_ok=True)


def format_bytes(value):
    for unit, size in (("TB", 10**12), ("GB", 10**9), ("MB", 10**6), ("kB", 10**3)):
        if value >= size:
            return f"{value / size:.1f} {unit}".replace(".0 ", " ")
    return f"{value} bytes"
