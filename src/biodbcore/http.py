import email.utils
import math
import os
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

import requests
from urllib3.util import parse_url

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
KNOWN_HOSTS = (NCBI_DOMAIN, "ebi.ac.uk", "rcsb.org", "uniprot.org")
MAX_REDIRECTS = 5
REDIRECTS = (301, 302, 303, 307, 308)
RETRYABLE = (requests.Timeout, requests.ConnectionError, requests.exceptions.ChunkedEncodingError)


def _in_domain(host, domain):
    return host == domain or host.endswith("." + domain)


def origin(url):
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}".lower()


def hosts_for(domains, *endpoints):
    return tuple(domains) + tuple(origin(endpoint) for endpoint in endpoints)


def host_of(url):
    if not isinstance(url, str) or "\\" in url or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        return None
    try:
        ours, theirs = urlsplit(url).hostname, parse_url(url).host
    except ValueError:
        return None
    return ours if ours and theirs and ours == theirs.lower() else None


def address_allowed(url, hosts):
    host = host_of(url)
    if host is None:
        return False
    parts = urlsplit(url)
    if "://" in "".join(hosts) and origin(url) in hosts:
        return True
    return parts.scheme == "https" and not parts.username and not parts.password and any(
        "://" not in domain and _in_domain(host, domain) for domain in hosts
    )


class Client:
    def __init__(self, api_key=None, rates=None, sleep=time.sleep, clock=time.monotonic):
        self.api_key = api_key if api_key is not None else os.environ.get("NCBI_API_KEY") or None
        self.rates = dict(rates or {})
        self.sleep = sleep
        self.clock = clock
        self.session = requests.Session()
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
        if self.api_key and urlsplit(url).scheme == "https" and _in_domain(host_of(url) or "", NCBI_DOMAIN):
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
        start = url
        for _ in range(MAX_REDIRECTS + 1):
            response = self._send(method, url, params, headers, stream)
            location = response.headers.get("Location")
            if not allow_redirects or response.status_code not in REDIRECTS or not location:
                return response
            response.close()
            target = urljoin(response.url, location)
            if not address_allowed(target, hosts_for(KNOWN_HOSTS, start)):
                raise SourceError(f"{urlsplit(start).hostname} redirected to {target[:200]}, which is not an https address of a known source.")
            if response.status_code == 303 and method != "HEAD":
                method = "GET"
            url, params = target, None
        raise SourceError(f"{urlsplit(start).hostname} redirected more than {MAX_REDIRECTS} times.")

    def _send(self, method, url, params, headers, stream):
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
                    allow_redirects=False,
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
