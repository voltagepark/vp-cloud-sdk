# coding: utf-8

"""Tests for vpcloud_client.streaming. No network: calls go through
httpx.MockTransport, or to a server on a loopback socket."""

import asyncio
import base64
import datetime
import email.utils
import json
import socket
import struct
import threading
import time

import httpx
import pytest

import vpcloud_client
from vpcloud_client import rest, routing, streaming
from vpcloud_client.credentials import AuthenticationError
from vpcloud_client.streaming import (
    TAIL_PROCEDURE,
    WATCH_PROCEDURE,
    ConnectError,
    atail,
    awatch,
    tail,
    watch,
)

BASE_URL = "http://observatory.test"
STREAM_HEADERS = {"content-type": "application/connect+json"}
UTC = datetime.timezone.utc


def envelope(message, flags=0):
    payload = message if isinstance(message, bytes) else json.dumps(message).encode()
    return struct.pack(">BI", flags, len(payload)) + payload


def end_stream(error=None, metadata=None):
    body = {}
    if error is not None:
        body["error"] = error
    if metadata is not None:
        body["metadata"] = metadata
    return envelope(body, flags=0x02)


def b64json(value):
    return base64.b64encode(json.dumps(value).encode()).decode()


def odd_chunks(data, sizes=(1, 3, 7, 2, 11)):
    """Split data into chunks that cut through envelope headers and payloads."""
    sizes = list(sizes)
    out, i, n = [], 0, 0
    while i < len(data):
        size = sizes[n % len(sizes)]
        out.append(data[i:i + size])
        i += size
        n += 1
    return out


class ChunkStream(httpx.SyncByteStream, httpx.AsyncByteStream):
    """A response body yielding the given chunks (or an endless generator),
    recording whether httpx closed it."""

    def __init__(self, chunks):
        self._chunks = chunks
        self.closed = False

    def _iter(self):
        return self._chunks() if callable(self._chunks) else iter(self._chunks)

    def __iter__(self):
        yield from self._iter()

    async def __aiter__(self):
        for chunk in self._iter():
            yield chunk

    def close(self):
        self.closed = True

    async def aclose(self):
        self.closed = True


def stream_response(data, status=200, headers=None):
    stream = data if isinstance(data, ChunkStream) else ChunkStream(odd_chunks(data))
    return httpx.Response(status, headers=headers if headers is not None else STREAM_HEADERS, stream=stream)


class Recorder:
    """MockTransport handler serving one queued response per request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        return self.responses.pop(0)

    def bodies(self):
        out = []
        for request in self.requests:
            flags, length = struct.unpack(">BI", request.content[:5])
            assert flags == 0
            assert length == len(request.content) - 5
            out.append(json.loads(request.content[5:]))
        return out


def config(**kwargs):
    kwargs.setdefault("observatory_access_token", "obs-token")
    return vpcloud_client.Configuration(**kwargs)


def sync_http(handler, base_url=BASE_URL):
    return httpx.Client(base_url=base_url, transport=httpx.MockTransport(handler))


def async_http(handler):
    return httpx.AsyncClient(base_url=BASE_URL, transport=httpx.MockTransport(handler))


def open_watch(handler, queries="DCGM_FI_DEV_GPU_UTIL", **kwargs):
    kwargs.setdefault("cluster_id", "c-1")
    return watch(config(), queries, http=sync_http(handler), **kwargs)


MATRIX = [{"metric": {"gpu": "0"}, "values": [[1700000000, "42"]]}]
SAMPLES = {
    "samples": {"name": "q0", "result": {"resultType": "matrix", "resultJson": b64json(MATRIX)}},
    "cursor": "v1:1",
}
CHANGE = {
    "change": {
        "name": "idle",
        "time": "2026-10-21T09:00:00.123456789Z",
        "appearedJson": [b64json({"metric": {"gpu": "1"}, "value": [1700000000, "3"]})],
        "disappearedJson": [b64json({"gpu": "2"})],
    },
    "cursor": "v1:2",
}
WATCH_HEARTBEAT = {"heartbeat": {}, "cursor": "v1:2"}


def test_request_is_one_enveloped_json_message_with_connect_headers():
    handler = Recorder(stream_response(end_stream()))
    with open_watch(handler, step="15s") as stream:
        assert list(stream) == []

    (request,) = handler.requests
    assert request.method == "POST"
    assert request.url.path == WATCH_PROCEDURE == "/observatory.v1.MetricsService/Watch"
    assert request.headers["content-type"] == "application/connect+json"
    assert request.headers["connect-protocol-version"] == "1"
    assert request.headers["authorization"] == "Bearer obs-token"
    assert "connect-accept-encoding" not in request.headers
    assert handler.bodies() == [{
        "queries": [{"name": "q0", "query": "DCGM_FI_DEV_GPU_UTIL"}],
        "mode": "WATCH_MODE_SAMPLES", "clusterId": "c-1", "step": "15s",
    }]


@pytest.mark.parametrize("queries, expected", [
    ("up", [{"name": "q0", "query": "up"}]),
    (["up", "down"], [{"name": "q0", "query": "up"}, {"name": "q1", "query": "down"}]),
    ({"iops": "sum(iops)", "bw": "sum(bw)"}, [{"name": "iops", "query": "sum(iops)"}, {"name": "bw", "query": "sum(bw)"}]),
])
def test_query_forms(queries, expected):
    handler = Recorder(stream_response(end_stream()))
    list(watch(config(), queries, cluster_id="c-1", http=sync_http(handler)))
    assert handler.bodies()[0]["queries"] == expected


def test_watch_changes_mode():
    handler = Recorder(stream_response(end_stream()))
    list(watch(config(), "up", cluster_id="c-1", mode="changes", step=30, http=sync_http(handler)))
    body = handler.bodies()[0]
    assert body["clusterId"] == "c-1"
    assert body["mode"] == "WATCH_MODE_CHANGES"
    assert body["step"] == "30s"


def test_org_wide_watch_has_no_cluster():
    handler = Recorder(stream_response(end_stream()))
    list(watch(config(), "up", http=sync_http(handler)))
    assert "clusterId" not in handler.bodies()[0]


@pytest.mark.parametrize("step, expected", [
    ("5m", "300s"), ("1m30s", "90s"), ("500ms", "0.5s"), ("1.5s", "1.5s"), ("300", "300s"), (2.5, "2.5s"),
    ("00:05:00", "300s"),
    (datetime.timedelta(minutes=5), "300s"),
])
def test_step_is_sent_in_seconds(step, expected):
    handler = Recorder(stream_response(end_stream()))
    list(watch(config(), "up", cluster_id="c-1", step=step, http=sync_http(handler)))
    assert handler.bodies()[0]["step"] == expected


def test_async_step_is_sent_in_seconds():
    handler = Recorder(stream_response(end_stream()))

    async def run():
        async with awatch(config(), "up", cluster_id="c-1", step="1h", http=async_http(handler)) as stream:
            return [event async for event in stream]

    assert asyncio.run(run()) == []
    assert handler.bodies()[0]["step"] == "3600s"


def test_bad_arguments():
    with pytest.raises(ValueError, match="invalid duration"):
        watch(config(), "up", cluster_id="c-1", step="5 minutes", http=sync_http(Recorder()))
    for step in (0, "0s", -30, datetime.timedelta(seconds=-1)):
        with pytest.raises(ValueError, match="must be positive"):
            watch(config(), "up", cluster_id="c-1", step=step, http=sync_http(Recorder()))
    with pytest.raises(ValueError, match="mode"):
        watch(config(), "up", cluster_id="c-1", mode="everything", http=sync_http(Recorder()))
    with pytest.raises(ValueError, match="at least one query"):
        watch(config(), [], cluster_id="c-1", http=sync_http(Recorder()))
    with pytest.raises(ValueError, match="cluster_id"):
        tail(config(), "*", cluster_id="", http=sync_http(Recorder()))
    for start_tail in (tail, atail):
        with pytest.raises(ValueError, match="since must be timezone-aware"):
            start_tail(config(), "*", cluster_id="c-1", since=datetime.datetime(2026, 1, 1))
    with pytest.raises(TypeError, match="ApiClient or Configuration"):
        watch(httpx.Client(base_url=BASE_URL), "up", cluster_id="c-1")


def test_api_client_and_configuration_both_work():
    for client in (config(), vpcloud_client.ApiClient(config())):
        handler = Recorder(stream_response(end_stream()))
        list(watch(client, "up", cluster_id="c-1", http=sync_http(handler)))
        assert handler.requests[0].headers["authorization"] == "Bearer obs-token"


@pytest.mark.parametrize("stream,cluster", [
    *((s, c) for s in (watch, awatch) for c in ("", " \n\t", 123)),
    *((s, c) for s in (tail, atail) for c in (None, "", " \n\t", 123)),
])
def test_stream_rejects_blank_cluster(stream, cluster):
    with pytest.raises(ValueError, match="cluster_id"):
        stream(config(), "up", cluster_id=cluster)


@pytest.mark.parametrize("stream", [watch, awatch])
@pytest.mark.parametrize(
    "queries", [None, "", " \t\n", [], {}, 123, b"up", ["up", " "], {"a": None}, {"a": "\n"}]
)
def test_watch_rejects_blank_query(stream, queries):
    with pytest.raises(ValueError, match="query"):
        stream(config(), queries, cluster_id="c-1")


@pytest.mark.parametrize("stream", [watch, awatch, tail, atail])
def test_stream_requires_cluster_and_query_before_auth_or_transport(stream, monkeypatch):
    cfg = config()
    monkeypatch.setattr(cfg, "auth_settings", lambda **kwargs: pytest.fail("unexpected auth"))
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: pytest.fail("unexpected HTTP client"))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: pytest.fail("unexpected async HTTP client"))
    with pytest.raises(ValueError, match="cluster_id must be a nonblank string"):
        stream(cfg, "*", **({"cluster_id": " "} if stream in (watch, awatch) else {}))
    field = "queries" if stream in (watch, awatch) else "query"
    with pytest.raises(ValueError, match=field):
        stream(cfg, cluster_id="c")


@pytest.mark.parametrize("stream", [tail, atail])
@pytest.mark.parametrize("query", [None, "", " \n", 123])
def test_tail_requires_query(stream, query):
    with pytest.raises(ValueError, match="query"):
        stream(config(), query, cluster_id="c")


@pytest.fixture
def opened(monkeypatch):
    """Streams the SDK opens with its own httpx client get an empty stream,
    and no region lists any cluster. Returns the host each stream opened."""
    hosts = []

    def handler(request):
        hosts.append(str(request.url).split("/observatory.v1.")[0])
        return stream_response(end_stream())

    def no_clusters(self, method, url, headers=None, body=None, post_params=None, _request_timeout=None):
        assert _request_timeout == routing.RESOLVE_TIMEOUT
        return rest.RESTResponse(FakeRESTResponse(200, {"clusters": []}))

    sync_client, async_client = httpx.Client, httpx.AsyncClient
    monkeypatch.setattr(streaming.httpx, "Client", lambda **kw: sync_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(streaming.httpx, "AsyncClient", lambda **kw: async_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(rest.RESTClientObject, "request", no_clusters)
    return hosts


class FakeRESTResponse:
    def __init__(self, status, body):
        import urllib3

        self.status = status
        self.reason = "OK"
        self.data = json.dumps(body).encode()
        self.headers = urllib3.HTTPHeaderDict({"content-type": "application/json"})


def test_default_http_targets_observatory_host(no_region_env, opened):
    stream = watch(config(observatory_host="https://beta.observatory.voltagepark.com"), "up", cluster_id="c-1")
    list(stream)
    assert opened == ["https://beta.observatory.voltagepark.com"]
    stream.close()
    assert stream._http.is_closed


@pytest.fixture
def no_region_env(monkeypatch, tmp_path):
    for k in (
        "VPCLOUD_REGION",
        "VPCLOUD_OBSERVATORY_HOST",
        "VPCLOUD_OBSERVATORY_ORG_HOST",
        "VPCLOUD_OBSERVATORY_AUTH0_DOMAIN",
    ):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(vpcloud_client.credentials.CredentialProvider, "CREDENTIALS_FILE", tmp_path / "credentials")


ORD1 = "https://ord1.observatory.voltagepark.com"
SEA1 = "https://sea1.observatory.voltagepark.com"
DFW2 = "https://dfw2.observatory.voltagepark.com"
IAD1 = "https://iad1.observatory.voltagepark.com"
DEFAULT = "https://observatory.voltagepark.com"


def opened_hosts(cfg, opened):
    """The host each stream kind opens against: watch for one cluster, tail,
    org-wide watch, then the async versions."""
    async def open_async():
        for stream in (awatch(cfg, "up", cluster_id="c-1"), atail(cfg, "error", cluster_id="c-1"), awatch(cfg, "up")):
            async with stream:
                [event async for event in stream]

    for stream in (watch(cfg, "up", cluster_id="c-1"), tail(cfg, "error", cluster_id="c-1"), watch(cfg, "up")):
        with stream:
            list(stream)
    asyncio.run(open_async())
    hosts = list(opened)
    opened.clear()
    return hosts


@pytest.mark.parametrize("kwargs,per_cluster,org_wide", [
    ({"region": "ord1"}, ORD1, DEFAULT),
    ({"region": "iad1"}, IAD1, DEFAULT),
    ({"region": "sea1"}, SEA1, DEFAULT),
    ({"region": "dfw2"}, DFW2, DEFAULT),
    ({"region": "ord1", "observatory_host": "https://proxy.example"}, "https://proxy.example", DEFAULT),
    ({"region": "sea1", "observatory_host": "https://proxy.example"}, "https://proxy.example", DEFAULT),
    (
        {"region": "sea1", "observatory_host": "https://proxy.example", "observatory_org_host": "https://org.example"},
        "https://proxy.example",
        "https://org.example",
    ),
])
def test_streams_open_against_the_regions_endpoint(no_region_env, opened, kwargs, per_cluster, org_wide):
    assert opened_hosts(config(**kwargs), opened) == [per_cluster, per_cluster, org_wide] * 2


def test_streams_ignore_an_unknown_env_region(no_region_env, opened, monkeypatch):
    monkeypatch.setenv("VPCLOUD_REGION", "ord-1")
    assert opened_hosts(config(), opened) == [IAD1, IAD1, DEFAULT] * 2
    monkeypatch.setenv("VPCLOUD_REGION", "ord1")
    assert opened_hosts(config(), opened) == [ORD1, ORD1, DEFAULT] * 2


def test_harbor_token_is_never_sent(monkeypatch, tmp_path):
    provider = vpcloud_client.credentials.CredentialProvider
    monkeypatch.setattr(provider, "CREDENTIALS_FILE", tmp_path / "credentials")
    for k in ("VPCLOUD_CLIENT_ID", "VPCLOUD_CLIENT_SECRET", "VPCLOUD_OBSERVATORY_ACCESS_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    handler = Recorder(stream_response(end_stream()))
    stream = watch(vpcloud_client.Configuration(access_token="harbor-token"), "up", cluster_id="c-1", http=sync_http(handler))
    with pytest.raises(AuthenticationError):
        list(stream)
    assert handler.requests == []


TOKEN_EXPIRED_DETAIL = {
    "type": "google.rpc.ErrorInfo",
    "value": "",
    "debug": {"reason": "token_expired", "domain": "observatory.voltagepark.com"},
}


@pytest.mark.parametrize("error", [
    {"code": "unavailable", "message": "draining"},
    {"code": "unauthenticated", "message": "session jwt expired", "details": [TOKEN_EXPIRED_DETAIL]},
    {"code": "unauthenticated", "message": "caller access token expired; reopen the stream with a fresh token"},
])
def test_token_is_fetched_per_connect(error):
    tokens = iter(["Bearer t1", "Bearer t2"])
    cfg = config()
    cfg.auth_settings = lambda service=None: {"bearerAuth": {"value": next(tokens)}}
    handler = Recorder(
        stream_response(envelope(SAMPLES) + end_stream(error=error)),
        stream_response(end_stream(error={"code": "unavailable", "message": "draining"})),
    )
    with pytest.raises(ConnectError):
        list(
            watch(
                cfg,
                "up",
                cluster_id="c-1",
                http=sync_http(handler),
                reconnect=True,
                reconnect_backoff=0,
                max_reconnect_attempts=0,
            )
        )
    assert [r.headers["authorization"] for r in handler.requests] == ["Bearer t1", "Bearer t2"]
    assert handler.bodies()[1]["cursor"] == SAMPLES["cursor"]


@pytest.mark.parametrize("error", [
    {"code": "unauthenticated", "message": "invalid API token"},
    {
        "code": "unauthenticated",
        "message": "invalid API token",
        "details": [
            {"type": "google.rpc.ErrorInfo", "debug": {"reason": "invalid_token", "domain": "observatory.voltagepark.com"}}
        ],
    },
    {
        "code": "unauthenticated",
        "message": "invalid API token",
        "details": [{"type": "google.rpc.ErrorInfo", "debug": {"reason": "token_expired", "domain": "other.example"}}],
    },
    {
        "code": "unauthenticated",
        "message": "invalid API token",
        "details": [
            {"type": "google.rpc.DebugInfo", "debug": {"reason": "token_expired", "domain": "observatory.voltagepark.com"}}
        ],
    },
    {"code": "permission_denied", "message": "no", "details": [TOKEN_EXPIRED_DETAIL]},
])
def test_invalid_credentials_do_not_reconnect(error):
    handler = Recorder(stream_response(end_stream(error=error)))
    with pytest.raises(ConnectError):
        list(open_watch(handler, reconnect=True, reconnect_backoff=0))
    assert len(handler.requests) == 1


def test_streaming_timeout_is_a_read_timeout_not_a_total():
    handler = Recorder(stream_response(end_stream()))
    list(open_watch(handler, read_timeout=45))
    timeout = handler.requests[0].extensions["timeout"]
    assert timeout["read"] == 45
    assert timeout["connect"] == 10


def test_base_url_path_prefix_is_kept():
    handler = Recorder(stream_response(end_stream()))
    list(tail(config(), "*", cluster_id="c-1", http=sync_http(handler, base_url="http://gw.test/observatory")))
    assert handler.requests[0].url.path == "/observatory" + TAIL_PROCEDURE


def test_parses_messages_split_across_chunk_boundaries_and_skips_heartbeats():
    data = envelope(SAMPLES) + envelope(WATCH_HEARTBEAT) + envelope(CHANGE) + end_stream()
    for sizes in [(1,), (2, 5), (3, 7, 1, 13), (len(data),)]:
        handler = Recorder(stream_response(ChunkStream(odd_chunks(data, sizes))))
        with open_watch(handler) as stream:
            events = list(stream)
            assert stream.cursor == "v1:2"

        assert [e.kind for e in events] == ["samples", "change"]
        samples, change = events
        assert samples.name == "q0"
        assert samples.result_type == "matrix"
        assert samples.result == MATRIX
        assert samples.cursor == "v1:1"
        assert change.name == "idle"
        assert change.time == datetime.datetime(2026, 10, 21, 9, 0, 0, 123456, tzinfo=UTC)
        assert change.appeared == [{"metric": {"gpu": "1"}, "value": [1700000000, "3"]}]
        assert change.disappeared == [{"gpu": "2"}]


def test_samples_series():
    (event,) = list(open_watch(Recorder(stream_response(envelope(SAMPLES) + end_stream()))))
    (series,) = event.series()
    assert series.labels == {"gpu": "0"}
    assert [(s.timestamp, s.value) for s in series.samples] == [(1700000000.0, 42.0)]


def test_include_heartbeats_yields_them():
    data = envelope(WATCH_HEARTBEAT) + envelope(SAMPLES) + end_stream()
    events = list(open_watch(Recorder(stream_response(data)), include_heartbeats=True))
    assert [e.kind for e in events] == ["heartbeat", "samples"]
    assert events[0].is_heartbeat
    assert events[0].series() == []


def test_end_stream_ok_exposes_trailers():
    data = envelope(SAMPLES) + end_stream(metadata={"x-trace": ["abc"]})
    with open_watch(Recorder(stream_response(data))) as stream:
        assert len(list(stream)) == 1
        assert stream.trailers == {"x-trace": ["abc"]}
        assert stream.response_headers["content-type"] == "application/connect+json"


def test_end_stream_error_raises_connect_error_after_earlier_messages():
    details = [{"type": "google.rpc.ErrorInfo", "value": "AAAA"}]
    data = envelope(SAMPLES) + end_stream(
        error={"code": "permission_denied", "message": "cluster not in org", "details": details},
        metadata={"x-trace": ["abc"]},
    )
    received = []
    with pytest.raises(ConnectError) as info:
        for event in open_watch(Recorder(stream_response(data))):
            received.append(event)
    assert [e.kind for e in received] == ["samples"]
    err = info.value
    assert (err.code, err.message, err.details, err.metadata, err.http_status) == (
        "permission_denied", "cluster not in org", details, {"x-trace": ["abc"]}, None)
    assert str(err) == "permission_denied: cluster not in org"


def test_non_200_connect_json_error():
    response = httpx.Response(401, json={"code": "unauthenticated", "message": "invalid API token"})
    with pytest.raises(ConnectError) as info:
        list(open_watch(Recorder(response)))
    assert (info.value.code, info.value.message, info.value.http_status) == ("unauthenticated", "invalid API token", 401)


def test_non_200_without_connect_body_maps_http_status():
    response = httpx.Response(503, text="upstream connect error")
    with pytest.raises(ConnectError) as info:
        list(tail(config(), "*", cluster_id="c-1", http=sync_http(Recorder(response))))
    assert (info.value.code, info.value.message, info.value.http_status) == ("unavailable", "upstream connect error", 503)


@pytest.mark.parametrize("status, code", [
    (400, "invalid_argument"),
    (401, "unauthenticated"),
    (403, "permission_denied"),
    (404, "unimplemented"),
    (429, "resource_exhausted"),
    (500, "unknown"),
    (502, "unavailable"),
    (503, "unavailable"),
    (504, "unavailable"),
    (418, "unknown"),
])
def test_http_status_without_connect_body_maps_to_a_code(status, code):
    with pytest.raises(ConnectError) as info:
        list(open_watch(Recorder(httpx.Response(status, text="from a proxy"))))
    assert (info.value.code, info.value.http_status, info.value.retry_after) == (
        code,
        status,
        None,
    )


def test_connect_body_code_wins_over_the_http_status():
    response = httpx.Response(429, json={"code": "unavailable", "message": "draining"})
    with pytest.raises(ConnectError) as info:
        list(open_watch(Recorder(response)))
    assert (info.value.code, info.value.http_status) == ("unavailable", 429)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(429, text="slow down", headers={"Retry-After": "30"}),
        httpx.Response(
            429,
            json={"code": "resource_exhausted", "message": "too many streams"},
            headers={"Retry-After": "30"},
        ),
    ],
)
def test_rate_limit_raises_with_retry_after_and_is_not_reconnected(response):
    handler = Recorder(response)
    with pytest.raises(ConnectError) as info:
        list(open_watch(handler, reconnect=True, reconnect_backoff=0))
    assert (info.value.code, info.value.http_status, info.value.retry_after) == (
        "resource_exhausted",
        429,
        30.0,
    )
    assert len(handler.requests) == 1


def test_retry_after_may_be_an_http_date_and_garbage_is_ignored():
    def retry_after(value):
        response = httpx.Response(503, text="overloaded", headers={"Retry-After": value})
        with pytest.raises(ConnectError) as info:
            list(open_watch(Recorder(response)))
        return info.value.retry_after

    when = datetime.datetime.now(UTC) + datetime.timedelta(seconds=60)
    assert 50 < retry_after(email.utils.format_datetime(when, usegmt=True)) <= 60
    assert retry_after("-5") == 0.0
    assert retry_after("soon") is None
    assert retry_after("inf") is None


def test_in_band_errors_have_no_retry_after():
    data = end_stream(error={"code": "unavailable", "message": "draining"})
    with pytest.raises(ConnectError) as info:
        list(open_watch(Recorder(stream_response(data))))
    assert info.value.retry_after is None


def test_unexpected_content_type_is_an_error():
    response = httpx.Response(200, headers={"content-type": "text/html"}, text="<html>")
    with pytest.raises(ConnectError, match="unexpected content-type"):
        list(open_watch(Recorder(response)))


def test_compressed_message_is_rejected():
    data = envelope(b"\x1f\x8b-not-really-gzip", flags=0x01) + end_stream()
    with pytest.raises(ConnectError, match="compressed") as info:
        list(open_watch(Recorder(stream_response(data))))
    assert info.value.code == "internal"


def test_stream_without_end_message_is_unavailable():
    with pytest.raises(ConnectError, match="end-of-stream") as info:
        list(open_watch(Recorder(stream_response(envelope(SAMPLES)))))
    assert info.value.code == "unavailable"


def test_read_timeout_is_reported_as_unavailable():
    def stalls():
        yield envelope(WATCH_HEARTBEAT)
        raise httpx.ReadTimeout("timed out")

    with pytest.raises(ConnectError, match="connection presumed dead") as info:
        list(open_watch(Recorder(stream_response(ChunkStream(stalls))), read_timeout=30))
    assert info.value.code == "unavailable"


def test_tail_decodes_lines_and_heartbeats():
    line = {"_time": "2026-10-21T09:00:00.5Z", "_msg": "hello", "_stream": '{app="x"}'}
    data = envelope({"lineJson": b64json(line), "cursor": line["_time"]}) + envelope({"heartbeat": {}}) + end_stream()
    handler = Recorder(stream_response(data))
    offset = datetime.timezone(datetime.timedelta(hours=2))
    since = datetime.datetime(2026, 10, 21, 10, 0, tzinfo=offset)
    with tail(config(), "*", cluster_id="c-1", since=since, include_heartbeats=True, http=sync_http(handler)) as stream:
        events = list(stream)
        assert stream.cursor == line["_time"]
    assert [e.kind for e in events] == ["line", "heartbeat"]
    assert events[0].line == line
    assert events[1].cursor == ""
    assert handler.bodies() == [{"clusterId": "c-1", "query": "*", "since": "2026-10-21T08:00:00Z"}]


def test_breaking_out_of_the_loop_closes_the_http_stream():
    def endless():
        while True:
            yield envelope(SAMPLES)

    body = ChunkStream(endless)
    with open_watch(Recorder(stream_response(body))) as stream:
        for n, _ in enumerate(stream):
            if n == 2:
                break
        assert not body.closed
    assert body.closed
    assert list(stream) == []


def test_raw_httpx_client_needs_base_url():
    with pytest.raises(ValueError, match="base_url"):
        watch(config(), "up", cluster_id="c-1", http=httpx.Client(transport=httpx.MockTransport(Recorder())))


def test_reconnect_resumes_from_last_cursor_after_unavailable():
    handler = Recorder(
        stream_response(envelope(SAMPLES) + end_stream(error={"code": "unavailable", "message": "server draining"})),
        stream_response(envelope(CHANGE) + end_stream()),
        stream_response(end_stream(error={"code": "unavailable", "message": "server draining"})),
    )
    stream = open_watch(handler, reconnect=True, reconnect_backoff=0, max_reconnect_attempts=0)
    events = []
    with stream, pytest.raises(ConnectError):
        for event in stream:
            events.append(event)
    assert [e.kind for e in events] == ["samples", "change"]
    bodies = handler.bodies()
    assert "cursor" not in bodies[0]
    assert bodies[1]["cursor"] == "v1:1"
    assert bodies[2]["cursor"] == "v1:2"  # a clean end after messages also resumes
    assert stream.reconnects == 2


def test_reconnect_after_connection_breaks():
    def breaks():
        yield envelope(SAMPLES)
        raise httpx.RemoteProtocolError("peer closed connection")

    handler = Recorder(
        stream_response(ChunkStream(breaks)),
        stream_response(end_stream(error={"code": "unavailable"})),
    )
    events = []
    with pytest.raises(ConnectError):
        for event in open_watch(
            handler, reconnect=True, reconnect_backoff=0, max_reconnect_attempts=0
        ):
            events.append(event)
    assert [e.kind for e in events] == ["samples"]
    assert handler.bodies()[1]["cursor"] == "v1:1"


def test_reconnect_does_not_retry_non_retryable_codes():
    handler = Recorder(stream_response(end_stream(error={"code": "permission_denied", "message": "no"})))
    with pytest.raises(ConnectError) as info:
        list(open_watch(handler, reconnect=True, reconnect_backoff=0))
    assert info.value.code == "permission_denied"
    assert len(handler.requests) == 1


def test_reconnect_gives_up_after_max_attempts_without_messages():
    unavailable = end_stream(error={"code": "unavailable", "message": "draining"})
    handler = Recorder(*[stream_response(unavailable) for _ in range(4)])
    with pytest.raises(ConnectError) as info:
        list(open_watch(handler, reconnect=True, reconnect_backoff=0, max_reconnect_attempts=3))
    assert info.value.code == "unavailable"
    assert len(handler.requests) == 4


class Sleeps:
    """Stands in for ServerStream._wake, recording each reconnect delay
    instead of waiting it out."""

    def __init__(self):
        self.delays = []

    def wait(self, delay):
        self.delays.append(delay)
        return False

    def set(self):
        pass


@pytest.fixture
def jitter(monkeypatch):
    """Sets the reconnect jitter's random draw: jitter(0.0) is none, jitter(1.0)
    the most."""
    def set_draw(value):
        monkeypatch.setattr(vpcloud_client.streaming.random, "random", lambda: value)
    set_draw(0.0)
    return set_draw


@pytest.fixture
def async_sleeps(monkeypatch):
    """Records each asyncio.sleep the stream makes, without waiting."""
    delays = []
    real_sleep = asyncio.sleep

    async def sleep(delay):
        delays.append(delay)
        await real_sleep(0)

    monkeypatch.setattr(vpcloud_client.streaming.asyncio, "sleep", sleep)
    return delays


UNAVAILABLE = end_stream(error={"code": "unavailable", "message": "draining"})
QUIET_LIFETIMES = 8
"""More quiet lifetimes in a row than the default 5 reconnect attempts allow failures."""
LINE = {"_time": "2026-10-21T09:00:00.5Z", "_msg": "hello"}


def collect_until_error(stream):
    """Iterate stream until it raises ConnectError; returns (events, error)."""
    events = []
    with pytest.raises(ConnectError) as info:
        for event in stream:
            events.append(event)
    return events, info.value


def heartbeat_then_errors(n):
    """n attempts that each send a heartbeat, then fail with a numbered unavailable."""
    return [
        stream_response(
            envelope(WATCH_HEARTBEAT)
            + end_stream(error={"code": "unavailable", "message": f"draining {i}"})
        )
        for i in range(n)
    ]


def quiet_lifetimes(heartbeat):
    """QUIET_LIFETIMES attempts that each send a heartbeat, then end cleanly."""
    return [stream_response(envelope(heartbeat) + end_stream()) for _ in range(QUIET_LIFETIMES)]


def test_heartbeat_then_error_attempts_raise_the_last_error_after_max_reconnects():
    handler = Recorder(*heartbeat_then_errors(6))
    events, err = collect_until_error(
        open_watch(handler, include_heartbeats=True, reconnect=True, reconnect_backoff=0)
    )
    # The first attempt and the default 5 reconnects all fail before any data.
    assert [e.kind for e in events] == ["heartbeat"] * 6
    assert (err.code, err.message) == ("unavailable", "draining 5")
    assert len(handler.requests) == 6


def test_quiet_changes_watch_runs_past_six_lifetimes():
    handler = Recorder(
        *quiet_lifetimes(WATCH_HEARTBEAT), stream_response(envelope(CHANGE) + end_stream())
    )
    with open_watch(handler, mode="changes", reconnect=True, reconnect_backoff=0) as stream:
        event = next(stream)
        assert stream.reconnects == QUIET_LIFETIMES
    assert event.kind == "change"
    assert len(handler.requests) == QUIET_LIFETIMES + 1
    assert handler.bodies()[0]["mode"] == "WATCH_MODE_CHANGES"


class QuietTail(Recorder):
    start = datetime.datetime(2026, 10, 21, 5, tzinfo=UTC)

    def __call__(self, request):
        attempt = len(self.requests)
        self.requests.append(request)
        body = self.bodies()[-1]
        now = self.start + datetime.timedelta(minutes=30 * attempt)
        field = "cursor" if body.get("cursor") else "since"
        resume = body.get(field)
        if resume and datetime.datetime.fromisoformat(resume.replace("Z", "+00:00")) < now - datetime.timedelta(hours=1):
            error = {"code": "invalid_argument", "message": f"{field} must be within the last 1h0m0s"}
            return stream_response(end_stream(error=error))
        if attempt:
            assert body["cursor"] == self.watermark
        if attempt == QUIET_LIFETIMES:
            return stream_response(envelope({"lineJson": b64json(LINE), "cursor": LINE["_time"]}) + end_stream())
        self.watermark = (now + datetime.timedelta(minutes=29, seconds=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
        error = None
        if attempt == 3:
            error = {
                "code": "unauthenticated",
                "message": "caller access token expired; reopen the stream with a fresh token",
                "details": [TOKEN_EXPIRED_DETAIL],
            }
        return stream_response(envelope({"heartbeat": {}, "cursor": self.watermark}) + end_stream(error=error))


@pytest.mark.parametrize("start", [None, "cursor", "since"])
def test_quiet_tail_runs_past_six_lifetimes(start):
    handler = QuietTail()
    old = handler.start - datetime.timedelta(minutes=55)
    kwargs = {"cursor": old.isoformat()} if start == "cursor" else {"since": old if start else None}
    with tail(
        config(),
        "*",
        cluster_id="c-1",
        reconnect=True,
        reconnect_backoff=0,
        http=sync_http(handler),
        **kwargs,
    ) as stream:
        event = next(stream)
    assert event.line == LINE
    assert len(handler.requests) == QUIET_LIFETIMES + 1


def test_tail_without_a_cursor_reopens_from_when_it_first_opened():
    heartbeat = {"heartbeat": {}}
    handler = Recorder(
        stream_response(envelope(heartbeat) + end_stream()),
        stream_response(envelope(heartbeat) + end_stream()),
        stream_response(
            envelope({"lineJson": b64json(LINE), "cursor": LINE["_time"]}) + end_stream()
        ),
        stream_response(UNAVAILABLE),
    )
    before = datetime.datetime.now(UTC)
    collect_until_error(
        tail(
            config(),
            "*",
            cluster_id="c-1",
            reconnect=True,
            reconnect_backoff=0,
            max_reconnect_attempts=0,
            http=sync_http(handler),
        )
    )
    first, second, third, after_line = handler.bodies()
    assert first == {"clusterId": "c-1", "query": "*"}
    opened = datetime.datetime.fromisoformat(second["since"].replace("Z", "+00:00"))
    assert before <= opened <= datetime.datetime.now(UTC)
    assert third["since"] == second["since"]
    assert after_line == {"clusterId": "c-1", "query": "*", "cursor": LINE["_time"]}


def test_tail_reconnects_keep_an_explicit_since():
    since = datetime.datetime(2026, 10, 21, 8, 0, tzinfo=UTC)
    handler = Recorder(
        stream_response(envelope({"heartbeat": {}}) + end_stream()), stream_response(UNAVAILABLE)
    )
    collect_until_error(
        tail(
            config(),
            "*",
            cluster_id="c-1",
            since=since,
            reconnect=True,
            reconnect_backoff=0,
            max_reconnect_attempts=0,
            http=sync_http(handler),
        )
    )
    assert [b["since"] for b in handler.bodies()] == ["2026-10-21T08:00:00Z"] * 2


def test_a_clean_end_resets_the_failure_count(jitter):
    clean = stream_response(envelope(WATCH_HEARTBEAT) + end_stream())
    handler = Recorder(*heartbeat_then_errors(2), clean, *heartbeat_then_errors(2))
    stream = open_watch(handler, reconnect=True, reconnect_backoff=1, max_reconnect_attempts=2)
    stream._wake = sleeps = Sleeps()
    _, err = collect_until_error(stream)
    # After the reset, the second failed reconnect raises, as at the start.
    assert sleeps.delays == [1, 2, 1, 2]
    assert err.message == "draining 1"
    assert len(handler.requests) == 5


def test_max_reconnect_attempts_counts_failed_reconnects_not_the_first_attempt():
    handler = Recorder(*heartbeat_then_errors(3))
    _, err = collect_until_error(
        open_watch(handler, reconnect=True, reconnect_backoff=0, max_reconnect_attempts=2)
    )
    assert err.message == "draining 2"
    assert len(handler.requests) == 3
    handler = Recorder(*heartbeat_then_errors(1))
    _, err = collect_until_error(
        open_watch(handler, reconnect=True, reconnect_backoff=0, max_reconnect_attempts=0)
    )
    assert len(handler.requests) == 1


class FakeClock:
    """Stands in for streaming._clock; response bodies move it forward."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr(vpcloud_client.streaming, "_clock", fake)
    return fake


CUTS = 12
"""More proxy cuts in a row than the default 5 reconnect attempts allow failures."""


def held_then_cut(clock, seconds, heartbeat=WATCH_HEARTBEAT, every=15):
    """An attempt that receives a heartbeat every `every` seconds for `seconds`,
    then a proxy cuts the connection."""
    def chunks():
        for _ in range(int(seconds // every)):
            clock.now += every
            yield envelope(heartbeat)
        raise httpx.RemoteProtocolError("proxy closed the connection")
    return stream_response(ChunkStream(chunks))


def hung_until_read_timeout(clock, seconds=60):
    """An attempt whose connection stays open but sends nothing until the read times out."""
    def chunks():
        clock.now += seconds
        raise httpx.ReadTimeout("timed out")
        yield b""  # pragma: no cover - makes this a generator
    return stream_response(ChunkStream(chunks))


def test_an_attempt_alive_past_read_timeout_resets_the_failure_count(clock, jitter):
    handler = Recorder(
        *heartbeat_then_errors(2), held_then_cut(clock, 120), *heartbeat_then_errors(2)
    )
    stream = open_watch(handler, reconnect=True, reconnect_backoff=1, max_reconnect_attempts=2)
    stream._wake = sleeps = Sleeps()
    _, err = collect_until_error(stream)
    # The 2-minute attempt resets the count, as data or a clean end would.
    assert sleeps.delays == [1, 2, 1, 2]
    assert err.message == "draining 1"
    assert len(handler.requests) == 5


def test_quiet_watch_behind_a_proxy_that_cuts_every_two_minutes_runs_indefinitely(clock, jitter):
    handler = Recorder(
        *[held_then_cut(clock, 120) for _ in range(CUTS)],
        stream_response(envelope(CHANGE) + end_stream()),
    )
    with open_watch(handler, mode="changes", reconnect=True) as stream:
        stream._wake = sleeps = Sleeps()
        event = next(stream)
    assert event.kind == "change"
    assert len(handler.requests) == CUTS + 1
    # No cut counted as a failure, so every wait stays at the floor.
    assert sleeps.delays == [0.5] * CUTS


@pytest.mark.parametrize("attempt", [
    lambda clock: held_then_cut(clock, 30),
    hung_until_read_timeout,
], ids=["cut-after-30s", "hung-until-read-timeout"])
def test_attempts_that_fail_before_read_timeout_still_raise_after_max_reconnects(
    clock, jitter, attempt
):
    handler = Recorder(*[attempt(clock) for _ in range(6)])
    stream = open_watch(handler, reconnect=True)
    stream._wake = sleeps = Sleeps()
    _, err = collect_until_error(stream)
    assert err.code == "unavailable"
    assert len(handler.requests) == 6
    assert sleeps.delays == [0.5, 1, 2, 4, 8]


def test_the_configured_read_timeout_sets_how_long_an_attempt_must_hold(clock, jitter):
    handler = Recorder(*[held_then_cut(clock, 120) for _ in range(6)])
    stream = open_watch(handler, reconnect=True, read_timeout=300)
    stream._wake = Sleeps()
    collect_until_error(stream)
    assert len(handler.requests) == 6
    assert open_watch(Recorder(), read_timeout=None)._options.alive_after() == 60


def test_tail_heartbeat_only_attempts_count_toward_the_reconnect_limit():
    handler = Recorder(
        *[stream_response(envelope({"heartbeat": {}}) + UNAVAILABLE) for _ in range(3)]
    )
    with pytest.raises(ConnectError):
        list(
            tail(
                config(),
                "*",
                cluster_id="c-1",
                reconnect=True,
                reconnect_backoff=0,
                max_reconnect_attempts=2,
                http=sync_http(handler),
            )
        )
    assert len(handler.requests) == 3


def test_reconnect_delay_floors_at_the_backoff_and_doubles_until_data_arrives(jitter):
    handler = Recorder(
        stream_response(envelope(SAMPLES) + UNAVAILABLE),
        stream_response(envelope(WATCH_HEARTBEAT) + UNAVAILABLE),
        stream_response(envelope(WATCH_HEARTBEAT) + UNAVAILABLE),
        stream_response(envelope(CHANGE) + UNAVAILABLE),
        stream_response(UNAVAILABLE),
        stream_response(UNAVAILABLE),
        stream_response(UNAVAILABLE),
    )
    stream = open_watch(handler, reconnect=True, reconnect_backoff=1, max_reconnect_attempts=3)
    stream._wake = sleeps = Sleeps()
    with pytest.raises(ConnectError):
        list(stream)
    # Data resets the doubling, but the reconnect after it still waits the
    # backoff; heartbeats reset nothing.
    assert sleeps.delays == [1, 2, 4, 1, 2, 4]
    assert len(handler.requests) == 7


@pytest.mark.parametrize("backoff, ceiling", [(1, 30), (40, 40)])
def test_reconnect_delay_with_jitter_never_exceeds_the_cap(jitter, backoff, ceiling):
    jitter(1.0)
    handler = Recorder(*heartbeat_then_errors(7))
    stream = open_watch(
        handler, reconnect=True, reconnect_backoff=backoff, max_reconnect_attempts=6
    )
    stream._wake = sleeps = Sleeps()
    collect_until_error(stream)
    assert max(sleeps.delays) == ceiling
    assert all(backoff <= d <= ceiling for d in sleeps.delays)
    if backoff == 1:
        assert sleeps.delays == [1.5, 3, 6, 12, 24, 30]


def test_retry_after_may_exceed_the_cap(jitter):
    handler = Recorder(
        httpx.Response(503, text="overloaded", headers={"Retry-After": "45"}),
        stream_response(UNAVAILABLE),
    )
    stream = open_watch(handler, reconnect=True, max_reconnect_attempts=1)
    stream._wake = sleeps = Sleeps()
    collect_until_error(stream)
    assert sleeps.delays == [45.0]


@pytest.mark.parametrize("draw, delay", [(0.0, 2.0), (1.0, 3.0)])
def test_reconnect_after_data_waits_the_backoff_plus_jitter(jitter, draw, delay):
    jitter(draw)
    handler = Recorder(
        stream_response(envelope(SAMPLES) + UNAVAILABLE), stream_response(UNAVAILABLE)
    )
    stream = open_watch(handler, reconnect=True, reconnect_backoff=2, max_reconnect_attempts=0)
    stream._wake = sleeps = Sleeps()
    events, _ = collect_until_error(stream)
    assert [e.kind for e in events] == ["samples"]
    assert sleeps.delays == [delay]


def test_default_reconnect_after_data_is_never_immediate():
    handler = Recorder(
        stream_response(envelope(SAMPLES) + UNAVAILABLE), stream_response(UNAVAILABLE)
    )
    stream = open_watch(handler, reconnect=True, max_reconnect_attempts=0)
    stream._wake = sleeps = Sleeps()
    collect_until_error(stream)
    (delay,) = sleeps.delays
    assert 0.5 <= delay <= 0.75


def test_reconnect_after_a_clean_end_waits_the_backoff(jitter):
    handler = Recorder(
        stream_response(envelope(WATCH_HEARTBEAT) + end_stream()), stream_response(UNAVAILABLE)
    )
    stream = open_watch(handler, reconnect=True, reconnect_backoff=2, max_reconnect_attempts=0)
    stream._wake = sleeps = Sleeps()
    collect_until_error(stream)
    assert sleeps.delays == [2.0]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(503, text="overloaded", headers={"Retry-After": "7"}),
        httpx.Response(
            503,
            json={"code": "unavailable", "message": "overloaded"},
            headers={"Retry-After": "7"},
        ),
    ],
)
def test_reconnect_waits_at_least_retry_after(jitter, response):
    handler = Recorder(response, stream_response(UNAVAILABLE))
    stream = open_watch(handler, reconnect=True, reconnect_backoff=0.5, max_reconnect_attempts=1)
    stream._wake = sleeps = Sleeps()
    events, _ = collect_until_error(stream)
    assert events == []
    assert sleeps.delays == [7.0]
    assert len(handler.requests) == 2


def test_no_reconnect_by_default():
    handler = Recorder(stream_response(end_stream(error={"code": "unavailable", "message": "draining"})))
    with pytest.raises(ConnectError):
        list(open_watch(handler))
    assert len(handler.requests) == 1


def test_cursor_argument_is_the_initial_cursor():
    handler = Recorder(stream_response(end_stream()))
    with open_watch(handler, cursor="v1:9") as stream:
        assert stream.cursor == "v1:9"
        list(stream)
    assert handler.bodies()[0]["cursor"] == "v1:9"


def test_async_watch_parses_split_messages():
    async def run():
        data = envelope(SAMPLES) + envelope(WATCH_HEARTBEAT) + envelope(CHANGE) + end_stream()
        handler = Recorder(stream_response(ChunkStream(odd_chunks(data, (2, 9)))))
        async with awatch(config(), "up", cluster_id="c-1", http=async_http(handler)) as stream:
            events = [e async for e in stream]
            assert stream.cursor == "v1:2"
        return handler, events

    handler, events = asyncio.run(run())
    assert [e.kind for e in events] == ["samples", "change"]
    assert events[0].result == MATRIX
    assert handler.bodies()[0]["clusterId"] == "c-1"
    assert handler.requests[0].headers["authorization"] == "Bearer obs-token"


def test_async_tail_end_stream_error():
    async def run():
        data = envelope({"heartbeat": {}}) + end_stream(error={"code": "resource_exhausted", "message": "lagged"})
        async with atail(config(), "*", cluster_id="c-1", http=async_http(Recorder(stream_response(data)))) as stream:
            return [e async for e in stream]

    with pytest.raises(ConnectError) as info:
        asyncio.run(run())
    assert (info.value.code, info.value.message) == ("resource_exhausted", "lagged")


def test_async_non_200_error():
    async def run():
        response = httpx.Response(403, json={"code": "permission_denied", "message": "missing scope"})
        async with atail(config(), "*", cluster_id="c-1", http=async_http(Recorder(response))) as stream:
            return [e async for e in stream]

    with pytest.raises(ConnectError) as info:
        asyncio.run(run())
    assert (info.value.code, info.value.http_status) == ("permission_denied", 403)


def test_async_breaking_out_closes_the_http_stream():
    def endless():
        while True:
            yield envelope({"heartbeat": {}, "cursor": "v1:1"})

    body = ChunkStream(endless)

    async def run():
        async with awatch(config(), "up", cluster_id="c-1", include_heartbeats=True, http=async_http(Recorder(stream_response(body)))) as s:
            n = 0
            async for _ in s:
                n += 1
                if n == 3:
                    break
            assert not body.closed

    asyncio.run(run())
    assert body.closed


def test_async_reconnect_resumes_from_cursor():
    async def run():
        handler = Recorder(
            stream_response(envelope(SAMPLES) + end_stream(error={"code": "unavailable", "message": "draining"})),
            stream_response(end_stream(error={"code": "invalid_argument", "message": "bad"})),
        )
        events = []
        with pytest.raises(ConnectError) as info:
            async with awatch(config(), "up", cluster_id="c-1", reconnect=True, reconnect_backoff=0, http=async_http(handler)) as stream:
                async for event in stream:
                    events.append(event)
        return handler, events, info.value

    handler, events, err = asyncio.run(run())
    assert [e.kind for e in events] == ["samples"]
    assert handler.bodies()[1]["cursor"] == "v1:1"
    assert err.code == "invalid_argument"


def test_async_heartbeat_then_error_attempts_raise_the_last_error_after_max_reconnects(
    async_sleeps,
):
    handler = Recorder(*heartbeat_then_errors(6))

    async def run():
        async with atail(config(), "*", cluster_id="c-1", reconnect=True, reconnect_backoff=0,
                         http=async_http(handler)) as stream:
            return [e async for e in stream]

    with pytest.raises(ConnectError) as info:
        asyncio.run(run())
    assert (info.value.code, info.value.message) == ("unavailable", "draining 5")
    assert len(handler.requests) == 6


@pytest.mark.parametrize("kind", ["watch", "tail"])
def test_async_quiet_streams_run_past_six_lifetimes(async_sleeps, kind):
    if kind == "watch":
        data = stream_response(envelope(CHANGE) + end_stream())
        handler = Recorder(*quiet_lifetimes(WATCH_HEARTBEAT), data)
        stream = awatch(
            config(),
            "up",
            cluster_id="c-1",
            mode="changes",
            reconnect=True,
            reconnect_backoff=0,
            http=async_http(handler),
        )
    else:
        handler = QuietTail()
        stream = atail(
            config(),
            "*",
            cluster_id="c-1",
            reconnect=True,
            reconnect_backoff=0,
            http=async_http(handler),
        )

    async def run():
        async with stream:
            return await stream.__anext__()

    event = asyncio.run(run())
    assert event.kind == ("change" if kind == "watch" else "line")
    assert len(async_sleeps) == QUIET_LIFETIMES
    assert len(handler.requests) == QUIET_LIFETIMES + 1
    bodies = handler.bodies()
    if kind == "tail":
        assert "since" not in bodies[0]
        assert len({b["cursor"] for b in bodies[1:]}) == QUIET_LIFETIMES
    else:
        assert not any("since" in b for b in bodies)


def test_async_quiet_tail_behind_a_proxy_that_cuts_every_two_minutes_runs_indefinitely(
    clock, jitter, async_sleeps
):
    line = stream_response(
        envelope({"lineJson": b64json(LINE), "cursor": LINE["_time"]}) + end_stream()
    )
    handler = Recorder(
        *[held_then_cut(clock, 120, heartbeat={"heartbeat": {}}) for _ in range(CUTS)], line
    )

    async def run():
        async with atail(
            config(), "*", cluster_id="c-1", reconnect=True, http=async_http(handler)
        ) as stream:
            return await stream.__anext__()

    assert asyncio.run(run()).line == LINE
    assert len(handler.requests) == CUTS + 1
    assert async_sleeps == [0.5] * CUTS


def test_async_attempts_that_fail_before_read_timeout_still_raise_after_max_reconnects(
    clock, jitter, async_sleeps
):
    handler = Recorder(*[held_then_cut(clock, 30, heartbeat={"heartbeat": {}}) for _ in range(6)])

    async def run():
        async with atail(
            config(), "*", cluster_id="c-1", reconnect=True, http=async_http(handler)
        ) as stream:
            return [e async for e in stream]

    with pytest.raises(ConnectError):
        asyncio.run(run())
    assert len(handler.requests) == 6
    assert async_sleeps == [0.5, 1, 2, 4, 8]


def test_async_reconnect_delay_floors_at_the_backoff_and_waits_out_retry_after(
    jitter, async_sleeps
):
    handler = Recorder(
        stream_response(envelope(SAMPLES) + UNAVAILABLE),
        stream_response(envelope(WATCH_HEARTBEAT) + UNAVAILABLE),
        httpx.Response(503, text="overloaded", headers={"Retry-After": "9"}),
        stream_response(envelope(WATCH_HEARTBEAT) + end_stream()),
        stream_response(UNAVAILABLE),
        stream_response(UNAVAILABLE),
        stream_response(UNAVAILABLE),
    )
    events = []

    async def run():
        async with awatch(
            config(),
            "up",
            cluster_id="c-1",
            reconnect=True,
            reconnect_backoff=1,
            max_reconnect_attempts=3,
            http=async_http(handler),
        ) as stream:
            async for event in stream:
                events.append(event)

    with pytest.raises(ConnectError):
        asyncio.run(run())
    assert [e.kind for e in events] == ["samples"]
    # Data floors the next wait; Retry-After lengthens one; a clean end resets the count.
    assert async_sleeps == [1, 2, 9.0, 1, 2, 4]
    assert len(handler.requests) == 7


def test_async_rate_limit_is_raised_not_reconnected(async_sleeps):
    handler = Recorder(httpx.Response(429, text="slow down", headers={"Retry-After": "12"}))

    async def run():
        async with awatch(
            config(), "up", cluster_id="c-1", reconnect=True, http=async_http(handler)
        ) as stream:
            return [e async for e in stream]

    with pytest.raises(ConnectError) as info:
        asyncio.run(run())
    assert (info.value.code, info.value.retry_after) == ("resource_exhausted", 12.0)
    assert async_sleeps == []
    assert len(handler.requests) == 1


class BlockingStream(ChunkStream):
    """A body that sends one message, then waits for more until httpx closes it."""

    def __init__(self, first):
        self.released = threading.Event()
        super().__init__(self._chunks_then_block)
        self._first = first

    def _chunks_then_block(self):
        yield self._first
        assert self.released.wait(10), "the stream was never closed"

    def close(self):
        super().close()
        self.released.set()


def iterate_in_thread(stream):
    """Iterate stream in a background thread; returns (thread, events, errors, first_event)."""
    events, errors, first_event = [], [], threading.Event()

    def run():
        try:
            for event in stream:
                events.append(event)
                first_event.set()
        except BaseException as e:  # noqa: BLE001 - the test asserts there were none
            errors.append(e)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, events, errors, first_event


def test_close_from_another_thread_ends_a_blocked_loop():
    body = BlockingStream(envelope(SAMPLES))
    stream = open_watch(Recorder(stream_response(body)))
    thread, events, errors, first_event = iterate_in_thread(stream)
    assert first_event.wait(5)

    stream.close()
    thread.join(5)

    assert not thread.is_alive()
    assert errors == []
    assert [e.kind for e in events] == ["samples"]
    assert body.closed
    stream.close()  # again, from this thread, once the loop has ended
    assert list(stream) == []


def test_close_from_another_thread_during_reconnect_backoff():
    unavailable = end_stream(error={"code": "unavailable", "message": "draining"})
    handler = Recorder(stream_response(envelope(SAMPLES) + unavailable), stream_response(unavailable))
    stream = open_watch(handler, reconnect=True, reconnect_backoff=30)
    thread, events, errors, first_event = iterate_in_thread(stream)
    assert first_event.wait(5)
    # The first attempt delivered a message and then failed, so the stream
    # waits out a 30s backoff before it reconnects.
    time.sleep(0.05)

    stream.close()
    thread.join(5)

    assert not thread.is_alive()
    assert errors == []
    assert len(handler.requests) == 1


def test_close_from_another_thread_interrupts_a_socket_read():
    """Over a real connection the read is blocked in the socket, which close()
    shuts down; nothing is sent after the first message."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    hold = threading.Event()

    def serve():
        conn, _ = listener.accept()
        with conn:
            conn.recv(65536)
            message = envelope(SAMPLES)
            conn.sendall(
                b"HTTP/1.1 200 OK\r\ncontent-type: application/connect+json\r\ntransfer-encoding: chunked\r\n\r\n"
                + b"%x\r\n" % len(message) + message + b"\r\n"
            )
            hold.wait(10)

    server = threading.Thread(target=serve, daemon=True)
    server.start()
    http = httpx.Client(base_url="http://127.0.0.1:%d" % listener.getsockname()[1])
    stream = watch(config(), "up", cluster_id="c-1", http=http)
    try:
        thread, events, errors, first_event = iterate_in_thread(stream)
        assert first_event.wait(5)

        started = time.monotonic()
        stream.close()
        thread.join(5)

        assert not thread.is_alive()
        assert time.monotonic() - started < 5
        assert errors == []
        assert [e.kind for e in events] == ["samples"]
    finally:
        hold.set()
        http.close()
        listener.close()
