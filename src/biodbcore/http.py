import email.utils
import math
import os
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import requests

from . import __version__
from .errors import SourceError

CONNECT_TIMEOUT = 10
READ_TIMEOUT = 60
RETRIES = 3
MAX_RETRY_AFTER = 60
NCBI_DOMAIN = "ncbi.nlm.nih.gov"
RATE_LIMITS = {NCBI_DOMAIN: 3.0, "ebi.ac.uk": 10.0, "rcsb.org": 2.0}
NCBI_RATE_WITH_KEY = 8.0
DEFAULT_RATE = 2.0
RETRYABLE = (requests.Timeout, requests.ConnectionError, requests.exceptions.ChunkedEncodingError)


def _in_domain(host, domain):
    return host == domain or host.endswith("." + domain)


class Client:
    def __init__(self, api_key=None, rates=None, sleep=time.sleep, clock=time.monotonic):
        self.api_key = api_key if api_key is not None else os.environ.get("NCBI_API_KEY") or None
        self.rates = dict(rates or {})
        self.sleep = sleep
        self.clock = clock
        self.session = _Session()
        self._next_slot = {}
        self._lock = threading.Lock()

    def rate_for(self, host):
        if host in self.rates:
            return self.rates[host]
        if self.api_key and _in_domain(host, NCBI_DOMAIN):
            return NCBI_RATE_WITH_KEY
        for domain, rate in RATE_LIMITS.items():
            if _in_domain(host, domain):
                return rate
        return DEFAULT_RATE

    def headers_for(self, url):
        headers = {"User-Agent": f"biodbcore/{__version__}"}
        if self.api_key and _in_domain(urlsplit(url).hostname or "", NCBI_DOMAIN):
            headers["api-key"] = self.api_key
        return headers

    def _wait_for_slot(self, host):
        with self._lock:
            now = self.clock()
            slot = max(now, self._next_slot.get(host, now))
            self._next_slot[host] = slot + 1.0 / self.rate_for(host)
        if slot > now:
            self.sleep(slot - now)

    def get(self, url, params=None, headers=None, stream=False):
        return self.request("GET", url, params=params, headers=headers, stream=stream)

    def head(self, url):
        return self.request("HEAD", url, allow_redirects=True)

    def request(self, method, url, params=None, headers=None, stream=False, allow_redirects=True):
        host = urlsplit(url).hostname or url
        merged = self.headers_for(url) | (headers or {})
        for attempt in range(RETRIES + 1):
            self._wait_for_slot(host)
            try:
                response = self.session.request(
                    method,
                    url,
                    params=params,
                    headers=merged,
                    stream=stream,
                    allow_redirects=allow_redirects,
                    timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                )
            except RETRYABLE as error:
                if attempt == RETRIES:
                    raise SourceError(f"{host} did not answer after {RETRIES + 1} tries: {type(error).__name__}.")
                self.sleep(2**attempt)
                continue
            except requests.RequestException as error:
                raise SourceError(f"{host} failed: {type(error).__name__}: {error}") from None
            if response.status_code == 429 or response.status_code >= 500:
                if attempt == RETRIES:
                    response.close()
                    raise SourceError(f"{host} answered HTTP {response.status_code} after {RETRIES + 1} tries.")
                wait = _retry_after(response) if response.status_code == 429 else 2**attempt
                response.close()
                self.sleep(wait)
                continue
            return response
        raise AssertionError("unreachable")


class _Session(requests.Session):
    def rebuild_auth(self, prepared_request, response):
        super().rebuild_auth(prepared_request, response)
        if not _in_domain(urlsplit(prepared_request.url).hostname or "", NCBI_DOMAIN):
            prepared_request.headers.pop("api-key", None)


def json_body(response, service, what):
    try:
        return response.json()
    except ValueError:
        raise SourceError(f"{service} did not answer with JSON for {what}.") from None


def _retry_after(response):
    value = response.headers.get("Retry-After", "").strip()
    if value.isdigit():
        seconds = int(value)
    else:
        try:
            moment = email.utils.parsedate_to_datetime(value)
            seconds = math.ceil((moment - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError):
            seconds = 1
    return min(max(seconds, 1), MAX_RETRY_AFTER)
