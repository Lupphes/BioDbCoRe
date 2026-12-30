import email.utils
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import biodbcore
from biodbcore import http
from biodbcore.errors import SourceError
from biodbcore.http import Client

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


class FakeTime:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def make_client(rates=None, **kwargs):
    fake = FakeTime()
    client = Client(rates=rates or {"127.0.0.1": 1000.0}, sleep=fake.sleep, clock=fake.clock, **kwargs)
    return client, fake


def test_client_name_and_timeouts(server, monkeypatch):
    url = server.add("/a", b"ok")
    client, _ = make_client()
    seen = {}
    original = client.session.request

    def spy(*args, **kwargs):
        seen.update(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(client.session, "request", spy)
    client.get(url)
    assert server.requests[0]["headers"]["User-Agent"] == f"biodbcore/{biodbcore.__version__}"
    assert seen["timeout"] == (10, 60)


def test_retry_after_is_respected(server):
    url = server.add("/a", b"ok", responses=[(429, {"Retry-After": "2"})])
    client, fake = make_client()
    assert client.get(url).content == b"ok"
    assert 2 in fake.sleeps
    assert len(server.data_requests("/a")) == 2


def test_retry_after_is_capped_at_60_seconds(server):
    url = server.add("/a", b"ok", responses=[(429, {"Retry-After": "3600"})])
    client, fake = make_client()
    client.get(url)
    assert max(fake.sleeps) == 60


def test_server_errors_are_retried_three_times_then_fail(server):
    url = server.add("/a", b"", status=503)
    client, _ = make_client()
    with pytest.raises(SourceError, match="127.0.0.1"):
        client.get(url)
    assert len(server.data_requests("/a")) == 4


def test_timeouts_are_retried(server, monkeypatch):
    import requests

    url = server.add("/a", b"ok")
    client, _ = make_client()
    original = client.session.request
    calls = []

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise requests.ReadTimeout("slow")
        return original(*args, **kwargs)

    monkeypatch.setattr(client.session, "request", flaky)
    assert client.get(url).content == b"ok"
    assert len(calls) == 2


def test_rate_limit_spaces_requests_per_host(server):
    url = server.add("/a", b"ok")
    client, fake = make_client(rates={"127.0.0.1": 2.0})
    for _ in range(3):
        client.get(url)
    assert fake.sleeps == [0.5, 0.5]


def test_rate_limits_follow_design():
    client = Client(api_key=None)
    assert client.rate_for("api.ncbi.nlm.nih.gov") == 3
    assert client.rate_for("ftp.ncbi.nlm.nih.gov") == 3
    assert client.rate_for("www.ebi.ac.uk") == 10
    assert client.rate_for("files.rcsb.org") == 2
    assert client.rate_for("example.org") == 2
    assert Client(api_key="k").rate_for("api.ncbi.nlm.nih.gov") == 8


def test_ncbi_api_key_only_for_ncbi_hosts(monkeypatch):
    monkeypatch.setenv("NCBI_API_KEY", "secret")
    client = Client()
    assert client.headers_for("https://api.ncbi.nlm.nih.gov/datasets/v2/x")["api-key"] == "secret"
    assert "api-key" not in client.headers_for("https://www.ebi.ac.uk/ena/portal/api/search")
    assert "api-key" not in client.headers_for("https://ncbi.nlm.nih.gov.example.org/x")


def test_requests_hold_no_email_address(server, monkeypatch):
    monkeypatch.setenv("NCBI_API_KEY", "")
    url = server.add("/a", b"ok")
    client, _ = make_client()
    client.get(url, params={"query": "tax_eq(4932)"})
    for request in server.requests:
        assert not EMAIL.search(request["full_path"])
        assert not any(EMAIL.search(value) for value in request["headers"].values())


def test_package_source_holds_no_email_address():
    package = Path(biodbcore.__file__).parent
    hits = [
        str(path)
        for path in package.rglob("*")
        if path.is_file() and path.suffix in {".py", ".json"} and EMAIL.search(path.read_text())
    ]
    assert hits == []


def test_broken_reply_is_retried_then_a_source_error(server):
    url = server.add("/a", b"x" * 5000, drops=4, drop_after=100)
    client, fake = make_client()
    with pytest.raises(SourceError, match=r"^127.0.0.1 did not answer after 4 tries: ChunkedEncodingError.$"):
        client.get(url)
    assert (len(server.data_requests("/a")), fake.sleeps) == (4, [1, 2, 4])


def test_api_key_is_not_sent_on_after_a_redirect_to_another_host(server, monkeypatch):
    monkeypatch.setattr(http, "NCBI_DOMAIN", "127.0.0.1")
    target = f"http://localhost:{server.httpd.server_port}/elsewhere"
    server.add("/elsewhere", b"ok")
    url = server.add("/start", b"", responses=[(302, {"Location": target})])
    client, _ = make_client(api_key="secret", rates={"127.0.0.1": 1000.0, "localhost": 1000.0})
    assert client.get(url).content == b"ok"
    first, second = server.requests
    assert first["headers"].get("api-key") == "secret"
    assert "api-key" not in {key.lower() for key in second["headers"]}


def test_retry_after_as_a_date(server):
    when = email.utils.format_datetime(datetime.now(timezone.utc) + timedelta(seconds=5), usegmt=True)
    url = server.add("/a", b"ok", responses=[(429, {"Retry-After": when})])
    client, fake = make_client()
    client.get(url)
    assert 3 <= max(fake.sleeps) <= 6
