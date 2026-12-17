# coding: utf-8

"""Tests for vpcloud_client.routing: where per-cluster and org-wide
Observability calls go, the retry of a misdirected per-cluster call, and the
retry of an org-wide call at another region. The HTTP layer is faked below
urllib3 and httpx; no network."""

import asyncio
import datetime
import json
import struct
from urllib.parse import urlsplit

import httpx
import pytest
import urllib3

import vpcloud_client
from vpcloud_client import routing, streaming
from vpcloud_client.exceptions import ApiException
from vpcloud_client.models.create_audit_query_request import CreateAuditQueryRequest
from vpcloud_client.models.logs_query_request import LogsQueryRequest
from vpcloud_client.models.query_range_request import QueryRangeRequest
from vpcloud_client.models.query_request import QueryRequest
from vpcloud_client.retry import RetryStrategy
from vpcloud_client.routing import PlacementCache, misdirect_hint, org_metrics, resolve_clusters
from vpcloud_client.streaming import ConnectError, awatch, tail, watch

APEX = "https://observatory.voltagepark.com"
BETA = "https://beta.observatory.voltagepark.com"
IAD1 = "https://iad1.observatory.voltagepark.com"
ORD1 = "https://ord1.observatory.voltagepark.com"
SEA1 = "https://sea1.observatory.voltagepark.com"
DFW1 = "https://dfw1.observatory.voltagepark.com"
DFW2 = "https://dfw2.observatory.voltagepark.com"
ARN1 = "https://arn1.observatory.voltagepark.com"
POOL = [SEA1, IAD1, DFW2, ORD1, DFW1]
SERVES_ORG_WIDE = {SEA1, IAD1, DFW2, ORD1, DFW1}
SERVES_ORG_WATCH = SERVES_ORG_WIDE - {DFW1}
START = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc)
END = START + datetime.timedelta(hours=1)


class Resp:
    def __init__(self, status, body, headers=None):
        self.status = status
        self.reason = "OK" if status == 200 else "ERR"
        self.data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.headers = urllib3.HTTPHeaderDict({"content-type": "application/json", **(headers or {})})


def host_of(url):
    parts = urlsplit(str(url))
    return f"{parts.scheme}://{parts.netloc}"


class Net:
    """Fake HTTP below urllib3 (the REST methods) and httpx (streams).

    catalogs: host -> the clusters its region lists (or an exception).
    answers: host -> queued answers for other requests: (status, body[,
    headers]) or an exception for REST, an httpx.Response or exception for
    streams. A host with nothing queued answers 200.
    """

    def __init__(self):
        self.catalogs = {}
        self.answers = {}
        self.requests = []
        self.resolves = []
        self.stream_bodies = []

    def answer(self, host, *answers):
        self.answers.setdefault(host, []).extend(answers)

    def hosts(self):
        return [host_of(url) for url in self.requests]

    def _next(self, host):
        queued = self.answers.get(host)
        return queued.pop(0) if queued else None

    def rest(self, method, url, timeout=None, **kw):
        host = host_of(url)
        if url.endswith(routing.RESOLVE_PROCEDURE):
            assert (method, kw.get("body"), timeout is not None) == ("POST", "{}", True)
            assert kw["headers"]["Connect-Protocol-Version"] == "1"
            assert kw["headers"]["Content-Type"] == "application/json"
            self.resolves.append(host)
            catalog = self.catalogs.get(host, [])
            if isinstance(catalog, BaseException):
                raise catalog
            if isinstance(catalog, tuple):
                return Resp(*catalog)
            return Resp(200, {"clusters": catalog})
        self.requests.append(url)
        answer = self._next(host) or (200, {})
        if isinstance(answer, BaseException):
            raise answer
        return Resp(*answer)

    def stream(self, request):
        host = host_of(request.url)
        self.requests.append(str(request.url))
        self.stream_bodies.append(json.loads(request.content[5:]))
        answer = self._next(host)
        if answer is None:
            return stream_response(end_stream())
        if isinstance(answer, BaseException):
            raise answer
        return answer


@pytest.fixture
def net(monkeypatch, tmp_path):
    for k in list(__import__("os").environ):
        if k.startswith("VPCLOUD_"):
            monkeypatch.delenv(k)
    monkeypatch.setattr(vpcloud_client.credentials.CredentialProvider, "CREDENTIALS_FILE", tmp_path / "credentials")
    fake = Net()
    monkeypatch.setattr(urllib3.PoolManager, "request", lambda pool, *a, **kw: fake.rest(*a, **kw))
    sync_client, async_client = httpx.Client, httpx.AsyncClient
    monkeypatch.setattr(streaming.httpx, "Client", lambda **kw: sync_client(transport=httpx.MockTransport(fake.stream), **kw))
    monkeypatch.setattr(streaming.httpx, "AsyncClient", lambda **kw: async_client(transport=httpx.MockTransport(fake.stream), **kw))
    monkeypatch.setattr(routing, "_choice", lambda candidates: sorted(candidates)[0])
    return fake


def config(**kwargs):
    kwargs.setdefault("observatory_access_token", "obs-token")
    return vpcloud_client.Configuration(**kwargs)


def listed(cluster_id, endpoint, site=""):
    return {"clusterId": cluster_id, "endpoint": endpoint, "site": site, "metricsReady": True, "logsReady": True}


def misdirected(endpoint="", site="", connect=False):
    info = {"reason": "misdirected", "domain": "observatory.voltagepark.com", "metadata": {}}
    if endpoint:
        info["metadata"]["endpoint"] = endpoint
    if site:
        info["metadata"]["region_hint"] = site
    if connect:
        detail = {"type": "google.rpc.ErrorInfo", "value": "", "debug": info}
        return {"code": "failed_precondition", "message": "misdirected", "details": [detail]}
    return {"code": 9, "message": "misdirected", "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", **info}]}


def envelope(message, flags=0):
    payload = json.dumps(message).encode()
    return struct.pack(">BI", flags, len(payload)) + payload


def end_stream(error=None):
    return envelope({"error": error} if error else {}, flags=0x02)


def stream_response(data, status=200, headers=None):
    return httpx.Response(status, headers=headers or {"content-type": "application/connect+json"}, content=data)


def every_cluster_call(api, cluster_id="c-1"):
    metrics = vpcloud_client.MetricsAPI(api)
    audit = vpcloud_client.KubernetesAuditAPI(api)
    metrics.query_metrics(cluster_id, QueryRequest(query="up"))
    metrics.query_metrics_range(cluster_id, QueryRangeRequest(query="up", start=START, end=END, step="60s"))
    vpcloud_client.LogsAPI(api).query_logs(cluster_id, LogsQueryRequest(query="error"))
    audit.get_audit_coverage(cluster_id)
    audit.create_audit_query(cluster_id, CreateAuditQueryRequest(start=START, end=END))
    audit.get_audit_query(cluster_id, "q-1")
    audit.get_audit_query_results(cluster_id, "q-1")
    audit.cancel_audit_query(cluster_id, "q-1")


def org_query(api):
    return vpcloud_client.MetricsAPI(api).query_org_metrics(QueryRequest(query="up"))


# REQ-6: per-cluster calls go to the cluster's regional endpoint, never the org-wide one.


def test_every_cluster_call_goes_to_the_region_that_lists_the_cluster(net):
    net.catalogs[ORD1] = [listed("c-1", ORD1, "ord1")]
    with vpcloud_client.ApiClient(config(region="sea1")) as api:
        every_cluster_call(api)
    assert net.hosts() == [ORD1] * 8
    assert sorted(net.resolves) == sorted(POOL)


def test_streams_for_a_cluster_go_to_its_region(net):
    net.catalogs[DFW2] = [listed("c-1", DFW2, "dfw2")]
    cfg = config()
    list(watch(cfg, "up", cluster_id="c-1"))
    list(tail(cfg, "error", cluster_id="c-1"))

    async def run():
        async with awatch(cfg, "up", cluster_id="c-1") as stream:
            return [event async for event in stream]

    asyncio.run(run())
    assert net.hosts() == [DFW2] * 3
    assert sorted(net.resolves) == sorted(POOL)


def test_regions_are_asked_once_per_ttl(net):
    net.catalogs[ORD1] = [listed("c-1", ORD1), listed("c-2", ORD1)]
    now = [1000.0]
    cfg = config()
    cfg.observatory_placements = PlacementCache(clock=lambda: now[0])
    with vpcloud_client.ApiClient(cfg) as api:
        vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
        vpcloud_client.MetricsAPI(api).query_metrics("c-2", QueryRequest(query="up"))
        assert len(net.resolves) == len(POOL)
        now[0] += routing.PLACEMENT_TTL
        vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
    assert len(net.resolves) == 2 * len(POOL)
    assert net.hosts() == [ORD1] * 3
    assert [(p.cluster_id, p.endpoint, p.source) for p in cfg.observatory_placements.entries()] == [
        ("c-1", ORD1, "resolve"), ("c-2", ORD1, "resolve"),
    ]


def test_a_cluster_no_region_lists_goes_to_the_regions_endpoint_without_asking_again(net):
    now = [1000.0]
    cfg = config(region="sea1")
    cfg.observatory_placements = PlacementCache(clock=lambda: now[0])
    with vpcloud_client.ApiClient(cfg) as api:
        vpcloud_client.MetricsAPI(api).query_metrics("c-9", QueryRequest(query="up"))
        vpcloud_client.MetricsAPI(api).query_metrics("c-9", QueryRequest(query="up"))
        assert len(net.resolves) == len(POOL)
        now[0] += routing.RESOLVE_INTERVAL
        vpcloud_client.MetricsAPI(api).query_metrics("c-9", QueryRequest(query="up"))
    assert len(net.resolves) == 2 * len(POOL)
    assert net.hosts() == [SEA1] * 3


def test_without_a_region_an_unlisted_cluster_goes_to_iad1_never_the_org_wide_endpoint(net):
    with vpcloud_client.ApiClient(config()) as api:
        every_cluster_call(api)
    assert set(net.hosts()) == {IAD1}


def test_the_serving_regions_entry_wins_and_the_org_wide_endpoint_is_never_a_placement(net):
    net.catalogs[IAD1] = [listed("c-1", ORD1, "ord1"), listed("c-2", APEX, "iad1"), listed("c-3", APEX)]
    net.catalogs[ORD1] = [dict(listed("c-1", ORD1, "ord1"), metricsReady=False)]
    result = resolve_clusters(config())
    assert [(c.cluster_id, c.endpoint, c.metrics_ready) for c in result.clusters] == [
        ("c-1", ORD1, False), ("c-2", IAD1, True), ("c-3", IAD1, True),
    ]
    assert result.failed == ()


def test_a_region_that_cant_list_its_clusters_doesnt_hide_the_others(net):
    net.catalogs[SEA1] = urllib3.exceptions.NewConnectionError(None, "refused")
    net.catalogs[DFW1] = ApiException(status=503)
    net.catalogs[ORD1] = [listed("c-1", ORD1)]
    result = resolve_clusters(vpcloud_client.ApiClient(config()))
    assert [c.cluster_id for c in result.clusters] == ["c-1"]
    assert sorted(f.endpoint for f in result.failed) == sorted([SEA1, DFW1])
    with vpcloud_client.ApiClient(config()) as api:
        vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
    assert net.hosts() == [ORD1]


def test_a_region_answering_a_connect_error_is_reported_and_the_others_still_place(net):
    net.catalogs[SEA1] = (503, {"code": "unavailable", "message": "draining"})
    net.catalogs[DFW2] = (401, {"code": "unauthenticated", "message": "bad token"})
    net.catalogs[ORD1] = [listed("c-1", ORD1, "ord1")]
    result = resolve_clusters(config())
    assert [c.cluster_id for c in result.clusters] == ["c-1"]
    assert {f.endpoint: f.error.status for f in result.failed} == {SEA1: 503, DFW2: 401}


def test_resolve_sends_only_the_observatory_token(net, monkeypatch):
    calls = []

    def spy(pool, method, url, headers=None, **kw):
        calls.append(headers)
        return net.rest(method, url, headers=headers, **kw)

    monkeypatch.setattr(urllib3.PoolManager, "request", spy)
    resolve_clusters(config(access_token="harbor-token"))
    assert {h["Authorization"] for h in calls} == {"Bearer obs-token"}


def test_a_per_request_token_also_asks_the_regions(net, monkeypatch):
    calls = []

    def spy(pool, method, url, headers=None, **kw):
        calls.append((method, headers["Authorization"]))
        return net.rest(method, url, headers=headers, **kw)

    monkeypatch.setattr(urllib3.PoolManager, "request", spy)
    net.catalogs[ORD1] = [listed("c-1", ORD1)]
    auth = {"in": "header", "key": "Authorization", "value": "Bearer req-token", "type": "bearer"}
    with vpcloud_client.ApiClient(vpcloud_client.Configuration()) as api:
        vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"), _request_auth=auth)
    assert net.hosts() == [ORD1]
    assert {authorization for _, authorization in calls} == {"Bearer req-token"}


@pytest.mark.parametrize("host", [BETA, "http://localhost:8080"])
def test_resolve_clusters_asks_only_an_explicit_or_beta_endpoint(net, host):
    net.catalogs[host] = [listed("c-1", host)]
    cfg = config(observatory_host=host)
    result = resolve_clusters(cfg)
    assert [c.cluster_id for c in result.clusters] == ["c-1"]
    assert net.resolves == [host]
    assert cfg.observatory_placements.entries() == ()


@pytest.mark.parametrize("connect", [False, True])
def test_a_misdirected_answer_re_places_the_cluster_and_is_retried_once(net, connect):
    net.answer(SEA1, (400, misdirected(DFW2, "dfw2", connect=connect)))
    cfg = config(region="sea1")
    with vpcloud_client.ApiClient(cfg) as api:
        vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
        vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
    assert net.hosts() == [SEA1, DFW2, DFW2]
    placement = cfg.observatory_placements.get("c-1")
    assert (placement.endpoint, placement.site, placement.source) == (DFW2, "dfw2", "misdirect")


def test_a_second_misdirected_answer_is_raised(net):
    net.answer(SEA1, (400, misdirected(DFW2)))
    net.answer(DFW2, (400, misdirected(ORD1)))
    with vpcloud_client.ApiClient(config(region="sea1")) as api:
        with pytest.raises(ApiException) as err:
            vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
    assert err.value.status == 400
    assert net.hosts() == [SEA1, DFW2]


def test_the_misdirect_headers_fill_in_the_endpoint(net):
    net.answer(SEA1, (400, misdirected(), {routing.HOME_ENDPOINT_HEADER: ORD1, routing.REGION_HINT_HEADER: "ord1"}))
    with vpcloud_client.ApiClient(config(region="sea1")) as api:
        vpcloud_client.LogsAPI(api).query_logs("c-1", LogsQueryRequest(query="error"))
    assert net.hosts() == [SEA1, ORD1]


def test_a_misdirect_naming_the_org_wide_endpoint_goes_to_the_regional_one(net):
    net.answer(SEA1, (400, misdirected(APEX, "iad1")))
    with vpcloud_client.ApiClient(config(region="sea1")) as api:
        vpcloud_client.KubernetesAuditAPI(api).get_audit_coverage("c-1")
    assert net.hosts() == [SEA1, IAD1]


FOREIGN_HOSTS = ["http://169.254.169.254", "https://evil.example", "http://ord1.observatory.voltagepark.com"]


@pytest.mark.parametrize("foreign", FOREIGN_HOSTS)
def test_a_misdirect_naming_a_foreign_host_is_raised_and_never_gets_the_token(net, foreign):
    net.answer(SEA1, (400, misdirected(foreign)))
    cfg = config(region="sea1")
    with vpcloud_client.ApiClient(cfg) as api:
        with pytest.raises(ApiException):
            vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
    assert net.hosts() == [SEA1]
    assert cfg.observatory_placements.get("c-1") is None


def test_a_misdirect_naming_a_foreign_host_and_a_region_goes_to_that_regions_endpoint(net):
    net.answer(SEA1, (400, misdirected("https://evil.example", "ord1")))
    with vpcloud_client.ApiClient(config(region="sea1")) as api:
        vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
    assert net.hosts() == [SEA1, ORD1]


@pytest.mark.parametrize("foreign", FOREIGN_HOSTS)
def test_a_stream_misdirected_to_a_foreign_host_raises(net, foreign):
    net.answer(SEA1, stream_response(json.dumps(misdirected(foreign, connect=True)).encode(), status=400,
                                     headers={"content-type": "application/json"}))
    with pytest.raises(ConnectError):
        list(tail(config(region="sea1"), "error", cluster_id="c-1"))
    assert net.hosts() == [SEA1]


def test_a_listed_cluster_at_a_foreign_host_is_placed_at_its_region_or_the_listing_one(net):
    net.catalogs[ORD1] = [listed("c-1", "https://evil.example"), listed("c-2", "http://169.254.169.254", "dfw2")]
    cfg = config()
    result = resolve_clusters(cfg)
    assert [(c.cluster_id, c.endpoint) for c in result.clusters] == [("c-1", ORD1), ("c-2", DFW2)]
    with vpcloud_client.ApiClient(cfg) as api:
        vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
        vpcloud_client.MetricsAPI(api).query_metrics("c-2", QueryRequest(query="up"))
    assert net.hosts() == [ORD1, DFW2]


def test_a_default_port_still_names_the_org_wide_endpoint(net):
    net.catalogs[ORD1] = [listed("c-1", ORD1 + ":443")]
    with vpcloud_client.ApiClient(config(observatory_host=APEX + ":443")) as api:
        vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
    assert net.hosts() == [ORD1]
    assert routing.same_host(ORD1, ORD1 + ":443/")
    assert not routing.same_host(ORD1, "http://ord1.observatory.voltagepark.com")


def test_an_explicit_observatory_host_gets_every_cluster_call_and_no_placement(net):
    net.catalogs[ORD1] = [listed("c-1", ORD1)]
    net.answer("http://localhost:8080", (200, {}), (400, misdirected(ORD1)))
    with vpcloud_client.ApiClient(config(observatory_host="http://localhost:8080")) as api:
        vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
        with pytest.raises(ApiException):
            vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
    assert net.hosts() == ["http://localhost:8080"] * 2
    assert net.resolves == []


def test_beta_has_one_endpoint_for_everything(net):
    net.catalogs[ORD1] = [listed("c-1", ORD1)]
    for cfg in (config(observatory_host=BETA), config(observatory_auth0_domain="voltagepark-dev.us.auth0.com")):
        with vpcloud_client.ApiClient(cfg) as api:
            vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
            org_query(api)
    assert net.hosts() == [BETA] * 4
    assert net.resolves == []


def test_a_stream_opened_at_the_wrong_region_reopens_once_where_the_error_says(net):
    error = stream_response(json.dumps(misdirected(ORD1, "ord1", connect=True)).encode(), status=400,
                            headers={"content-type": "application/json"})
    net.answer(SEA1, error)
    cfg = config(region="sea1")
    list(tail(cfg, "error", cluster_id="c-1"))
    assert net.hosts() == [SEA1, ORD1]
    assert cfg.observatory_placements.get("c-1").endpoint == ORD1


def test_a_stream_misdirected_twice_raises(net):
    net.answer(SEA1, stream_response(json.dumps(misdirected(ORD1, connect=True)).encode(), status=400,
                                     headers={"content-type": "application/json"}))
    net.answer(ORD1, stream_response(json.dumps(misdirected(SEA1, connect=True)).encode(), status=400,
                                     headers={"content-type": "application/json"}))
    with pytest.raises(ConnectError) as err:
        list(watch(config(region="sea1"), "up", cluster_id="c-1", reconnect=True))
    assert err.value.code == "failed_precondition"
    assert net.hosts() == [SEA1, ORD1]


@pytest.mark.parametrize("body,headers,expected", [
    (misdirected(DFW2, "dfw2"), None, routing.Misdirect(DFW2, "dfw2")),
    (json.dumps(misdirected(DFW2 + "/", connect=True)), None, routing.Misdirect(DFW2, "")),
    (misdirected(), {"x-observatory-home-endpoint": DFW2}, routing.Misdirect(DFW2, "")),
    (misdirected(), None, None),
    ({"code": 7, "message": "denied", "details": [{"reason": "cluster_denied", "metadata": {"endpoint": DFW2}}]}, None, None),
    (b"<html>bad gateway</html>", None, None),
    ([], None, None),
])
def test_misdirect_hint(body, headers, expected):
    assert misdirect_hint(body, headers) == expected


# REQ-7: observatory_host never moves org-wide calls; only the org host setting does.


@pytest.mark.parametrize("kwargs,env,org_wide", [
    ({"observatory_host": "http://localhost:8080"}, {}, APEX),
    ({"observatory_host": "https://proxy.example", "region": "ord1"}, {}, APEX),
    ({}, {"VPCLOUD_OBSERVATORY_HOST": "http://localhost:8080"}, APEX),
    ({"region": "ord1"}, {}, APEX),
    ({"observatory_host": BETA}, {}, BETA),
    ({"observatory_host": "http://localhost:8080", "observatory_org_host": "http://localhost:8081"}, {}, "http://localhost:8081"),
    ({"observatory_host": "http://localhost:8080"}, {"VPCLOUD_OBSERVATORY_ORG_HOST": "http://localhost:8081"}, "http://localhost:8081"),
])
def test_observatory_host_does_not_redirect_org_wide_calls(net, monkeypatch, kwargs, env, org_wide):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    cfg = config(**kwargs)
    assert cfg.observatory_org_host == org_wide
    with vpcloud_client.ApiClient(cfg) as api:
        org_query(api)
        vpcloud_client.MetricsAPI(api).query_org_metrics_range(
            QueryRangeRequest(query="up", start=START, end=END, step="60s"))
    list(watch(cfg, "up"))
    assert net.hosts() == [org_wide] * 3


# REQ-8: an org-wide call the org-wide endpoint can't answer is retried once at another region.


def connection_refused():
    return urllib3.exceptions.MaxRetryError(None, "/v1/query", urllib3.exceptions.NewConnectionError(None, "refused"))


FAILS_OVER = {
    "connection refused": connection_refused(),
    "TLS": urllib3.exceptions.SSLError("certificate verify failed"),
    "TLS after retries": urllib3.exceptions.MaxRetryError(None, "/v1/query", urllib3.exceptions.SSLError("handshake")),
    "connection reset": urllib3.exceptions.ProtocolError("Connection aborted.", ConnectionResetError()),
    "502": (502, b"<html>bad gateway</html>"),
    "503": (503, {"code": 14, "message": "unavailable"}),
    "504": (504, b""),
    "500 unavailable": (500, {"code": 14, "message": "draining"}),
    "500 connect unavailable": (500, {"code": "unavailable", "message": "draining"}),
}

STAYS = {
    "400": (400, {"code": 3, "message": "bad query"}),
    "401": (401, {"code": 16, "message": "unauthenticated"}),
    "403": (403, {"code": 7, "message": "denied"}),
    "404": (404, {"code": 5}),
    "429": (429, {"code": 8, "message": "slow down"}),
    "429 unavailable": (429, {"code": "unavailable"}),
    "500 internal": (500, {"code": 13, "message": "internal"}),
    "501": (501, {"code": 12, "message": "not served here"}),
    "read timeout": urllib3.exceptions.ReadTimeoutError(None, "/v1/query", "read timed out"),
}


@pytest.mark.parametrize("failure", list(FAILS_OVER.values()), ids=list(FAILS_OVER))
def test_org_wide_failures_that_are_retried_at_another_region(net, failure):
    net.answer(APEX, failure)
    with vpcloud_client.ApiClient(config()) as api:
        org_query(api)
    assert net.hosts() == [APEX, DFW1]


def test_list_metric_names_fails_over_to_an_org_metrics_region(net):
    net.answer(APEX, (503, {"code": 14}))
    net.answer(DFW1, (200, {"names": ["read_iops"]}))
    with vpcloud_client.ApiClient(config(region="sea1")) as api:
        assert vpcloud_client.MetricsAPI(api).list_metric_names().names == ["read_iops"]
    assert net.requests == [APEX + "/v1/metric-names", DFW1 + "/v1/metric-names"]


@pytest.mark.parametrize("failure", list(STAYS.values()), ids=list(STAYS))
def test_org_wide_failures_that_are_not_retried(net, failure):
    net.answer(APEX, failure)
    with vpcloud_client.ApiClient(config()) as api:
        with pytest.raises(Exception):
            org_query(api)
    assert net.hosts() == [APEX]


def test_org_wide_failover_happens_once(net):
    net.answer(APEX, (503, {"code": 14}))
    net.answer(DFW1, (503, {"code": 14}))
    with vpcloud_client.ApiClient(config()) as api:
        with pytest.raises(ApiException) as err:
            org_query(api)
    assert err.value.status == 503
    assert net.hosts() == [APEX, DFW1]


def test_org_wide_failover_skips_the_region_that_answered(net):
    net.answer(APEX, (503, {"code": 14}, {routing.REALM_HEADER: "dfw1"}))
    with vpcloud_client.ApiClient(config()) as api:
        org_query(api)
    assert net.hosts() == [APEX, DFW2]


def test_org_wide_failover_goes_only_to_regions_that_serve_org_wide_metrics(net, monkeypatch):
    seen = []
    monkeypatch.setattr(routing, "_choice", lambda candidates: seen.append(sorted(candidates)) or candidates[0])
    net.answer(APEX, (503, {"code": 14}))
    with vpcloud_client.ApiClient(config(region="sea1")) as api:
        org_query(api)
    assert seen == [sorted(SERVES_ORG_WIDE)]


def test_an_org_wide_watch_fails_over_only_to_regions_that_serve_org_wide_watches(net, monkeypatch):
    seen = []
    monkeypatch.setattr(routing, "_choice", lambda candidates: seen.append(sorted(candidates)) or candidates[0])
    net.answer(APEX, httpx.ConnectError("refused"))
    list(watch(config(region="dfw2"), "up"))
    assert seen == [sorted(SERVES_ORG_WATCH)]
    assert DFW1 not in net.hosts()


@pytest.mark.parametrize("site", ["dfw1", "arn1"])
def test_regions_that_dont_serve_org_wide_watches_are_never_watch_failover_hosts(site):
    endpoint = routing.OBSERVATORY_REGIONS[site].host
    for _ in range(50):
        assert routing.failover_host(watch=True) != endpoint
    assert routing.failover_host("iad1", watch=True) in SERVES_ORG_WATCH - {IAD1}


def test_observatory_endpoint_keeps_its_three_fields():
    # Callers may unpack OBSERVATORY_REGIONS values as (host, org_metrics, pool).
    assert vpcloud_client.credentials.ObservatoryEndpoint._fields == ("host", "org_metrics", "pool")


def test_org_wide_failover_follows_the_retry_strategy(net, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    net.answer(APEX, (503, {"code": 14}), (503, {"code": 14}))
    cfg = config(retry_strategy=RetryStrategy(max_retries=1, jitter=False))
    with vpcloud_client.ApiClient(cfg) as api:
        org_query(api)
    assert net.hosts() == [APEX, APEX, DFW1]


@pytest.mark.parametrize("kwargs", [
    {"observatory_org_host": "https://org-proxy.example"},
    {"observatory_host": BETA},
])
def test_an_org_host_that_isnt_the_org_wide_endpoint_is_not_retried_elsewhere(net, kwargs):
    host = kwargs.get("observatory_org_host", BETA)
    net.answer(host, (503, {"code": 14}))
    with vpcloud_client.ApiClient(config(**kwargs)) as api:
        with pytest.raises(ApiException):
            org_query(api)
    assert net.hosts() == [host]


def test_cluster_calls_are_never_retried_at_another_region(net):
    net.catalogs[ORD1] = [listed("c-1", ORD1)]
    net.answer(ORD1, (503, {"code": 14}))
    with vpcloud_client.ApiClient(config()) as api:
        with pytest.raises(ApiException):
            vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
    assert net.hosts() == [ORD1]


SAMPLES = {"samples": {"name": "q0", "result": {"resultType": "vector", "resultJson": ""}}, "cursor": "v1:7"}


@pytest.mark.parametrize("failure", [
    httpx.ConnectError("refused"),
    httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED]"),
    stream_response(b"bad gateway", status=502, headers={"content-type": "text/html"}),
    stream_response(b"", status=503, headers={"content-type": "text/plain"}),
    stream_response(b"", status=504, headers={"content-type": "text/plain"}),
    stream_response(end_stream({"code": "unavailable", "message": "draining"})),
], ids=["connection", "TLS", "502", "503", "504", "unavailable"])
def test_an_org_wide_watch_that_cant_open_opens_once_at_another_region(net, failure):
    net.answer(APEX, failure)
    net.answer(DFW2, stream_response(envelope(SAMPLES) + end_stream()))
    events = list(watch(config(), "up"))
    assert [event.cursor for event in events] == ["v1:7"]
    assert net.hosts() == [APEX, DFW2]


@pytest.mark.parametrize("failure,code", [
    (stream_response(json.dumps({"code": "permission_denied"}).encode(), status=403,
                     headers={"content-type": "application/json"}), "permission_denied"),
    (stream_response(b"slow down", status=429, headers={"content-type": "text/plain"}), "resource_exhausted"),
    (stream_response(end_stream({"code": "invalid_argument", "message": "bad step"})), "invalid_argument"),
], ids=["403", "429", "invalid_argument"])
def test_an_org_wide_watch_is_not_retried_elsewhere_after_other_errors(net, failure, code):
    net.answer(APEX, failure)
    with pytest.raises(ConnectError) as err:
        list(watch(config(), "up"))
    assert err.value.code == code
    assert net.hosts() == [APEX]


@pytest.mark.parametrize("reconnect", [False, True])
def test_an_org_wide_watch_is_not_retried_elsewhere_after_a_read_timeout(net, reconnect):
    net.answer(APEX, httpx.ReadTimeout("no data"))
    with pytest.raises(ConnectError) as err:
        list(watch(config(), "up", reconnect=reconnect, reconnect_backoff=0, max_reconnect_attempts=0))
    assert err.value.code == "unavailable"
    assert set(net.hosts()) == {APEX}


@pytest.mark.parametrize("trailers,headers", [
    ({"x-observatory-realm": ["dfw2"]}, None),
    (None, {routing.REALM_HEADER: "dfw2"}),
], ids=["trailer", "header"])
def test_an_org_wide_watch_ending_unavailable_fails_over_away_from_the_realm_that_answered(net, trailers, headers):
    error = {"code": "unavailable", "message": "draining"}
    end = envelope({"error": error, **({"metadata": trailers} if trailers else {})}, flags=0x02)
    net.answer(APEX, stream_response(end, headers={"content-type": "application/connect+json", **(headers or {})}))
    list(watch(config(), "up"))
    assert net.hosts() == [APEX, IAD1]


def test_org_wide_failover_after_the_retry_strategy_skips_the_region_that_answered(net, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    failure = (503, {"code": 14}, {routing.REALM_HEADER: "dfw1"})
    net.answer(APEX, failure, failure)
    cfg = config(retry_strategy=RetryStrategy(max_retries=1, jitter=False))
    with vpcloud_client.ApiClient(cfg) as api:
        org_query(api)
    assert net.hosts() == [APEX, APEX, DFW2]


def test_an_org_wide_watch_reopen_resumes_its_cursor_at_another_region(net):
    net.answer(APEX, stream_response(envelope(SAMPLES) + end_stream({"code": "unavailable", "message": "max lifetime"})))
    net.answer(APEX, httpx.ConnectError("refused"))
    # A clean end always reconnects, so a failed reconnect ends the stream.
    net.answer(DFW2, httpx.ConnectError("refused"))
    with watch(config(), "up", reconnect=True, reconnect_backoff=0, max_reconnect_attempts=0) as stream:
        events = iter(stream)
        assert next(events).cursor == "v1:7"
        with pytest.raises(ConnectError):
            next(events)
    assert net.hosts() == [APEX, APEX, DFW2]
    assert [body.get("cursor") for body in net.stream_bodies] == [None, "v1:7", "v1:7"]


def test_an_async_org_wide_watch_fails_over_too(net):
    net.answer(APEX, httpx.ConnectError("refused"))

    async def run():
        async with awatch(config(), "up") as stream:
            return [event async for event in stream]

    assert asyncio.run(run()) == []
    assert net.hosts() == [APEX, DFW2]


# REQ-9: org_metrics asks a named region's endpoint and labels the result.


VECTOR = {"result": {"resultType": "vector",
                     "resultJson": "W3sibWV0cmljIjogeyJfX25hbWVfXyI6ICJ1cCJ9LCAidmFsdWUiOiBbMTczMTEwMDAwMCwgIjEiXX1d"}}


@pytest.mark.parametrize("region,host", [("ord1", ORD1), (" SEA1 ", SEA1), ("dfw1", DFW1), (None, APEX)])
def test_org_metrics_asks_the_named_region(net, region, host):
    net.answer(host, (200, VECTOR))
    result = org_metrics(config(), QueryRequest(query="up"), region=region)
    assert result.region == (region.strip().lower() if region else None)
    assert [s.labels for s in result.decode().series()] == [{"__name__": "up"}]
    assert net.hosts() == [host]
    assert net.requests[0].endswith("/v1/query")


def test_org_metrics_range_query(net):
    with vpcloud_client.ApiClient(config()) as api:
        result = org_metrics(api, QueryRangeRequest(
            query="up", start=START, end=END, step="60s"), region="iad1")
    assert result.region == "iad1"
    assert net.requests == [IAD1 + "/v1/query_range"]


def test_org_metrics_in_a_region_is_not_retried_elsewhere_and_does_not_leak(net):
    net.answer(ORD1, (503, {"code": 14}))
    with vpcloud_client.ApiClient(config()) as api:
        with pytest.raises(ApiException):
            org_metrics(api, QueryRequest(query="up"), region="ord1")
        org_query(api)
    assert net.hosts() == [ORD1, APEX]


@pytest.mark.parametrize("region", ["us-east-1", "arn1", "beta"])
def test_org_metrics_rejects_regions_outside_the_pool(net, region):
    with pytest.raises(ValueError, match="Valid regions: sea1, iad1, dfw2, ord1, dfw1"):
        org_metrics(config(), QueryRequest(query="up"), region=region)
    assert net.requests == []


def test_org_metrics_rejects_a_region_when_targeting_beta(net):
    with pytest.raises(ValueError, match="targets beta"):
        org_metrics(config(observatory_host=BETA), QueryRequest(query="up"), region="ord1")
    with pytest.raises(TypeError, match="QueryRequest"):
        org_metrics(config(), LogsQueryRequest(query="error"))
    assert net.requests == []


def test_a_copied_configuration_starts_with_no_placements():
    import copy

    cfg = config()
    cfg.observatory_placements.put("c-1", ORD1)
    clone = copy.deepcopy(cfg)
    assert clone.observatory_placements.get("c-1") is None
    assert cfg.observatory_placements.get("c-1").endpoint == ORD1
