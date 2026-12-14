# coding: utf-8

"""Routing and credential tests for the Observatory APIs (metrics, logs,
audit). Auth0 and the HTTP layer are faked; every assertion is on what the SDK
would have sent. No network."""

import base64
import datetime
import json

import httpx
import pytest
import urllib3

import vpcloud_client
from vpcloud_client import credentials, rest, routing
from vpcloud_client.credentials import AuthenticationError
from vpcloud_client.models.logs_query_request import LogsQueryRequest
from vpcloud_client.models.query_range_request import QueryRangeRequest
from vpcloud_client.models.query_request import QueryRequest

OBS = "https://observatory.voltagepark.com"
IAD1_OBS = "https://iad1.observatory.voltagepark.com"
HARBOR_SEA1 = "https://api.sea-1.voltagepark.com/harbor"
PROD = "voltagepark-harbor.us.auth0.com"
DEV = "voltagepark-dev.us.auth0.com"


class FakeResp:
    def __init__(self, status, body):
        self.status = status
        self.reason = "OK" if status == 200 else "ERR"
        self.data = json.dumps(body).encode()
        self.headers = urllib3.HTTPHeaderDict({"content-type": "application/json"})


@pytest.fixture
def wire(monkeypatch, tmp_path):
    """Fakes Auth0 and the HTTP layer; records token mints and requests."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(credentials.CredentialProvider, "CREDENTIALS_FILE", tmp_path / "credentials")
    for k in list(__import__("os").environ):
        if k.startswith("VPCLOUD_"):
            monkeypatch.delenv(k)

    state = {"mints": [], "requests": [], "deny": set(), "bad_secret": False, "expires_in": 86400,
             "responses": {"/v1/fleets": {"fleets": []}}, "resolves": []}

    def fake_post(url, json=None, headers=None, timeout=None):
        domain, audience = url.split("/")[2], json["audience"]
        state["mints"].append((domain, audience))
        req = httpx.Request("POST", url)
        if state["bad_secret"]:
            return httpx.Response(401, json={"error": "access_denied", "error_description": "Unauthorized"}, request=req)
        if audience in state["deny"]:
            return httpx.Response(403, json={
                "error": "access_denied",
                "error_description": f'Client is not authorized to access "{audience}".',
            }, request=req)
        return httpx.Response(200, json={"access_token": f"tok[{domain}|{audience}]", "expires_in": state["expires_in"]}, request=req)

    def fake_request(self, method, url, headers=None, body=None, post_params=None, _request_timeout=None):
        if _request_timeout == routing.RESOLVE_TIMEOUT:
            # The SDK asking each region where the clusters are: no region lists any.
            state["resolves"].append(url)
            return rest.RESTResponse(FakeResp(200, {"clusters": []}))
        state["requests"].append({"method": method, "url": url, "auth": (headers or {}).get("Authorization"), "body": body})
        for suffix, payload in state["responses"].items():
            if url.split("?")[0].endswith(suffix):
                return rest.RESTResponse(FakeResp(200, payload))
        return rest.RESTResponse(FakeResp(200, {}))

    monkeypatch.setattr(credentials.httpx, "post", fake_post)
    monkeypatch.setattr(rest.RESTClientObject, "request", fake_request)
    return state


def query(config, cluster="c-1"):
    with vpcloud_client.ApiClient(config) as api:
        return vpcloud_client.MetricsAPI(api).query_metrics(cluster, QueryRequest(query="up"))


def test_observatory_calls_get_their_own_audience_and_host(wire):
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret", region="sea1")
    with vpcloud_client.ApiClient(config) as api:
        vpcloud_client.FleetsAPI(api).list_fleets()
        vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
        vpcloud_client.MetricsAPI(api).query_org_metrics(QueryRequest(query="up"))
        vpcloud_client.ClustersAPI(api).resolve_clusters()

    harbor = [r for r in wire["requests"] if "/v1/fleets" in r["url"]]
    observatory = [r for r in wire["requests"] if "/v1/fleets" not in r["url"]]
    assert harbor[0]["url"].startswith("https://api.sea1.voltagepark.com/")
    assert harbor[0]["auth"] == f"Bearer tok[{PROD}|{HARBOR_SEA1}]"
    assert [r["url"] for r in observatory] == [
        SEA1_OBS + "/v1/clusters/c-1/query",
        OBS + "/v1/query",
        SEA1_OBS + "/v1/clusters",
    ]
    assert {r["auth"] for r in observatory} == {f"Bearer tok[{PROD}|{OBS}]"}


@pytest.mark.parametrize("payload", [{"names": ["read_iops", "write_iops"]}, {"names": []}, {}])
def test_list_metric_names(wire, payload):
    wire["responses"]["/v1/metric-names"] = payload
    with vpcloud_client.ApiClient(obs_config()) as api:
        response = vpcloud_client.MetricsAPI(api).list_metric_names()

    assert response.names == payload.get("names")
    assert wire["resolves"] == []
    assert wire["requests"] == [{
        "method": "GET", "url": OBS + "/v1/metric-names",
        "auth": f"Bearer tok[{PROD}|{OBS}]", "body": None,
    }]


def test_one_token_per_audience(wire):
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret", region="sea1")
    query(config)
    query(config)
    with vpcloud_client.ApiClient(config) as api:
        vpcloud_client.FleetsAPI(api).list_fleets()
        vpcloud_client.FleetsAPI(api).list_fleets()
    assert sorted(wire["mints"]) == sorted([(PROD, OBS), (PROD, HARBOR_SEA1)])


def test_query_text_is_sent_as_given(wire):
    text = ' \n up{job="workers"}\t'
    with vpcloud_client.ApiClient(obs_config()) as api:
        vpcloud_client.MetricsAPI(api).query_metrics(" c-1", QueryRequest(query=text))
    body = wire["requests"][0]["body"]
    assert "/clusters/%20c-1/query" in wire["requests"][0]["url"]
    assert (json.loads(body) if isinstance(body, str) else body) == {"query": text}


_WINDOW = {"start": "2026-01-01T00:00:00Z", "end": "2026-01-01T01:00:00Z"}
_RANGE = dict(_WINDOW, query="up", step="1m")
_MISSING = object()


_INVALID_PATH_IDS = (_MISSING, None, "", " \t\n", ".", "..", "/", "c1/logs", "a/../..", "a\\b")


@pytest.mark.parametrize("api_cls,method,kwargs", [
    (vpcloud_client.MetricsAPI, "query_metrics", {"query_request": {"query": "up"}}),
    (vpcloud_client.MetricsAPI, "query_metrics_range", {"query_range_request": _RANGE}),
    (vpcloud_client.LogsAPI, "query_logs", {"logs_query_request": {"query": "error"}}),
    (vpcloud_client.KubernetesAuditAPI, "get_audit_coverage", {}),
    (vpcloud_client.KubernetesAuditAPI, "create_audit_query", {"create_audit_query_request": _WINDOW}),
    (vpcloud_client.KubernetesAuditAPI, "get_audit_query", {"query_id": "q"}),
    (vpcloud_client.KubernetesAuditAPI, "get_audit_query_results", {"query_id": "q"}),
    (vpcloud_client.KubernetesAuditAPI, "cancel_audit_query", {"query_id": "q"}),
])
@pytest.mark.parametrize("suffix", ["", "_with_http_info", "_without_preload_content"])
def test_invalid_observatory_ids_never_reach_auth_or_transport(wire, api_cls, method, kwargs, suffix):
    with vpcloud_client.ApiClient(obs_config()) as client:
        call = getattr(api_cls(client), method + suffix)
        params = dict(kwargs, cluster_id="c")
        for field in params.keys() & {"cluster_id", "query_id"}:
            for value in _INVALID_PATH_IDS:
                invalid = dict(params)
                if value is _MISSING:
                    del invalid[field]
                else:
                    invalid[field] = value
                with pytest.raises(ValueError, match=field):
                    call(**invalid)
    assert not wire["mints"] and not wire["requests"]


@pytest.mark.parametrize("cluster", _INVALID_PATH_IDS[1:])
def test_positional_invalid_cluster_names_the_argument(wire, cluster):
    with vpcloud_client.ApiClient(obs_config()) as api, pytest.raises(ValueError, match="cluster_id"):
        vpcloud_client.MetricsAPI(api).query_metrics(cluster, QueryRequest(query="up"))
    assert not wire["mints"] and not wire["requests"]


@pytest.mark.parametrize("model,valid", [
    (QueryRequest, {"query": "up"}),
    (QueryRangeRequest, _RANGE),
    (LogsQueryRequest, {"query": "error"}),
    (vpcloud_client.CreateAuditQueryRequest, _WINDOW),
])
def test_observatory_request_requires_fields(model, valid):
    request = model(**valid)
    assert model.from_json(request.to_json()) == request
    for field in valid:
        for value in ((_MISSING, None, "", " \t\n") if field == "query" else (_MISSING, None)):
            invalid = dict(valid)
            if value is _MISSING:
                del invalid[field]
            else:
                invalid[field] = value
            with pytest.raises(ValueError, match=field):
                model(**invalid)


@pytest.mark.parametrize("api_cls,method,args,field", [
    (vpcloud_client.MetricsAPI, "query_metrics", ["c"], "query"),
    (vpcloud_client.MetricsAPI, "query_metrics_range", ["c"], "query"),
    (vpcloud_client.MetricsAPI, "query_org_metrics", [], "query"),
    (vpcloud_client.MetricsAPI, "query_org_metrics_range", [], "query"),
    (vpcloud_client.LogsAPI, "query_logs", ["c"], "query"),
    (vpcloud_client.KubernetesAuditAPI, "create_audit_query", ["c"], "start"),
])
def test_missing_and_empty_observatory_bodies_never_reach_transport(wire, api_cls, method, args, field):
    with vpcloud_client.ApiClient(obs_config()) as client:
        call = getattr(api_cls(client), method)
        with pytest.raises(ValueError, match="required"):
            call(*args)
        with pytest.raises(ValueError, match=field):
            call(*args, {})
    assert not wire["mints"] and not wire["requests"]


@pytest.mark.parametrize("step", ["5m", "00:05:00", 300, datetime.timedelta(minutes=5)])
def test_range_query_step_is_sent_in_seconds(wire, step):
    """The gateway takes a protobuf Duration ("300s") and answers "5m" with an error."""
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret")
    end = datetime.datetime(2026, 11, 23, tzinfo=datetime.timezone.utc)
    request = QueryRangeRequest(query="up", start=end - datetime.timedelta(hours=1), end=end, step=step)
    with vpcloud_client.ApiClient(config) as api:
        vpcloud_client.MetricsAPI(api).query_metrics_range("c-1", request)
        vpcloud_client.MetricsAPI(api).query_org_metrics_range(request)
    bodies = [r["body"] for r in wire["requests"]]
    assert [r["url"] for r in wire["requests"]] == [IAD1_OBS + "/v1/clusters/c-1/query_range", OBS + "/v1/query_range"]
    assert [(json.loads(b) if isinstance(b, str) else b)["step"] for b in bodies] == ["300s", "300s"]


@pytest.mark.parametrize("api_type,method,model,valid,field", [
    (vpcloud_client.MetricsAPI, "query_metrics", QueryRequest, {"query": "up"}, "time"),
    (vpcloud_client.MetricsAPI, "query_metrics_range", QueryRangeRequest, _RANGE, "start"),
    (vpcloud_client.MetricsAPI, "query_metrics_range", QueryRangeRequest, _RANGE, "end"),
    (vpcloud_client.LogsAPI, "query_logs", LogsQueryRequest, {"query": "up"}, "start"),
    (vpcloud_client.LogsAPI, "query_logs", LogsQueryRequest, {"query": "up"}, "end"),
])
def test_query_timestamps(wire, api_type, method, model, valid, field):
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret")
    naive = datetime.datetime(2026, 12, 7, 12, 21, 26, 69490)
    aware = naive.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=-5)))
    with vpcloud_client.ApiClient(config) as api:
        call = getattr(api_type(api), method)
        with pytest.raises(ValueError, match=f"^{field} must be timezone-aware"):
            call("c-1", model(**dict(valid, **{field: naive})))
        assert not wire["mints"]
        assert not wire["requests"]
        call("c-1", model(**dict(valid, **{field: aware})))
    body = wire["requests"][0]["body"]
    assert body[field] == "2026-12-07T17:21:26.069490Z"


@pytest.mark.parametrize("field", ["start", "end"])
def test_audit_timestamp_strings(wire, field):
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret")
    with vpcloud_client.ApiClient(config) as api:
        audit = vpcloud_client.KubernetesAuditAPI(api)
        request = vpcloud_client.CreateAuditQueryRequest(**dict(_WINDOW, **{field: "2026-01-01T10:00:00"}))
        with pytest.raises(ValueError, match=f"^{field} must be timezone-aware"):
            audit.create_audit_query("c-1", request)
        assert not wire["mints"] and not wire["requests"]
        request = vpcloud_client.CreateAuditQueryRequest(**dict(_WINDOW, **{field: "2026-01-01T10:00:00+02:00"}))
        audit.create_audit_query("c-1", request)
    assert wire["requests"][0]["body"][field] == "2026-01-01T08:00:00Z"


def test_beta_uses_the_dev_tenant(wire):
    query(vpcloud_client.Configuration(
        client_id="cid", client_secret="secret", observatory_host="https://beta.observatory.voltagepark.com"))
    assert wire["requests"][0]["url"].startswith("https://beta.observatory.voltagepark.com/")
    assert wire["mints"] == [(DEV, OBS)]


def test_regional_host_uses_the_prod_tenant(wire):
    query(vpcloud_client.Configuration(
        client_id="cid", client_secret="secret", observatory_host="https://sea1.observatory.voltagepark.com/"))
    assert wire["requests"][0]["url"] == "https://sea1.observatory.voltagepark.com/v1/clusters/c-1/query"
    assert wire["mints"] == [(PROD, OBS)]


def test_harbor_token_is_never_sent_to_observatory(wire):
    with pytest.raises(AuthenticationError):
        query(vpcloud_client.Configuration(access_token="harbor-token"))
    assert wire["requests"] == []


def test_missing_observatory_grant_names_the_audience(wire):
    wire["deny"].add(OBS)
    with pytest.raises(AuthenticationError, match="no access to https://observatory.voltagepark.com") as err:
        query(vpcloud_client.Configuration(client_id="cid", client_secret="s3cret-value"))
    assert (err.value.status_code, err.value.error, err.value.audience) == (403, "access_denied", OBS)
    assert "s3cret-value" not in str(err.value)
    assert wire["requests"] == []


def test_observatory_access_token_env(wire, monkeypatch):
    monkeypatch.setenv("VPCLOUD_OBSERVATORY_ACCESS_TOKEN", "obs-env-token")
    query(vpcloud_client.Configuration(access_token="harbor-token"))
    assert wire["requests"][0]["auth"] == "Bearer obs-env-token"


def test_responses_parse(wire):
    result = [{"metric": {"__name__": "up"}, "value": [1731100000, "1"]}]
    wire["responses"]["/v1/clusters/c-1/query"] = {
        "result": {"resultType": "vector", "resultJson": base64.b64encode(json.dumps(result).encode()).decode()}
    }
    wire["responses"]["/v1/clusters/c-1/audit/queries/q-1"] = {
        "queryId": "q-1", "state": "AUDIT_QUERY_STATE_SUCCEEDED", "statistics": {"bytesScanned": "123456789012", "eventCount": 3}
    }
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret")
    from vpcloud_client.results import decode_result

    assert decode_result(query(config)).result == result
    with vpcloud_client.ApiClient(config) as api:
        audit = vpcloud_client.KubernetesAuditAPI(api).get_audit_query("c-1", "q-1")
    assert audit.statistics.bytes_scanned == "123456789012" and audit.statistics.event_count == 3


def test_any_observatory_host_gets_the_observatory_token(wire):
    """The token follows the operation, not the host: a proxy, a private
    name or a typo still never receives the Harbor token."""
    config = vpcloud_client.Configuration(
        client_id="cid", client_secret="secret", region="sea1", observatory_host="http://localhost:8080")
    query(config)
    with vpcloud_client.ApiClient(config) as api:
        vpcloud_client.FleetsAPI(api).list_fleets()
    observatory = [r for r in wire["requests"] if r["url"].startswith("http://localhost:8080/")]
    harbor = [r for r in wire["requests"] if "/v1/fleets" in r["url"]]
    assert [r["auth"] for r in observatory] == [f"Bearer tok[{PROD}|{OBS}]"]
    assert harbor[0]["auth"] == f"Bearer tok[{PROD}|{HARBOR_SEA1}]"


def test_ignore_operation_servers_redirects_only_harbor(wire):
    config = vpcloud_client.Configuration(
        client_id="cid", client_secret="secret", host="https://harbor.example", region="sea1"
    )
    config.ignore_operation_servers = True
    query(config)
    with vpcloud_client.ApiClient(config) as api:
        vpcloud_client.FleetsAPI(api).list_fleets()
    assert wire["requests"][0]["url"] == SEA1_OBS + "/v1/clusters/c-1/query"
    assert wire["requests"][1]["url"] == "https://harbor.example/v1/fleets"


def test_observatory_auth0_domain_override(wire):
    query(vpcloud_client.Configuration(
        client_id="cid", client_secret="secret", observatory_host="https://observatory.internal.example",
        observatory_auth0_domain=DEV))
    assert wire["mints"] == [(DEV, OBS)]


def test_short_lived_token_is_reused(wire):
    wire["expires_in"] = 120  # shorter than the 5-minute refresh margin
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret")
    query(config)
    query(config)
    assert wire["mints"] == [(PROD, OBS)]


def test_absent_booleans_read_as_false(wire):
    """proto3 JSON omits a false boolean, so an untruncated result has no
    `truncated` at all."""
    wire["responses"]["/v1/clusters/c-1/audit/queries/q-1"] = {"queryId": "q-1", "statistics": {"eventCount": 3}}
    wire["responses"]["/v1/clusters/c-1/audit/queries/q-1/results"] = {"eventsJson": []}
    wire["responses"]["/v1/clusters"] = {"clusters": [{"clusterId": "c-1"}]}
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret")
    with vpcloud_client.ApiClient(config) as api:
        audit = vpcloud_client.KubernetesAuditAPI(api)
        assert audit.get_audit_query("c-1", "q-1").statistics.truncated is False
        assert audit.get_audit_query_results("c-1", "q-1").truncated is False
        cluster = vpcloud_client.ClustersAPI(api).resolve_clusters().clusters[0]
    assert (cluster.metrics_ready, cluster.logs_ready) == (False, False)
    wire["responses"]["/v1/clusters/c-1/audit/queries/q-1"] = {"queryId": "q-1", "statistics": {"truncated": True}}
    with vpcloud_client.ApiClient(config) as api:
        assert vpcloud_client.KubernetesAuditAPI(api).get_audit_query("c-1", "q-1").statistics.truncated is True


def list_fleets(config):
    with vpcloud_client.ApiClient(config) as api:
        return vpcloud_client.FleetsAPI(api).list_fleets()


@pytest.mark.parametrize("region,host,audience", [
    ("sea1", "https://api.sea1.voltagepark.com", "https://api.sea-1.voltagepark.com/harbor"),
    ("iad1", "https://api.iad1.voltagepark.com", "https://api.iad-1.voltagepark.com/harbor"),
    ("dfw2", "https://api.dfw2.voltagepark.com", "https://api.dfw-2.voltagepark.com/harbor"),
    ("ord1", "https://api.ord1.voltagepark.com", "https://api.ord-1.voltagepark.com/harbor"),
])
def test_region_sets_host_and_audience(wire, region, host, audience):
    list_fleets(vpcloud_client.Configuration(client_id="cid", client_secret="secret", region=region))
    assert wire["requests"][0]["url"] == host + "/v1/fleets"
    assert wire["mints"] == [(PROD, audience)]


def test_region_from_env(wire, monkeypatch):
    monkeypatch.setenv("VPCLOUD_REGION", " IAD1 ")
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret")
    list_fleets(config)
    assert config.region == "iad1"
    assert wire["requests"][0]["url"] == "https://api.iad1.voltagepark.com/v1/fleets"


def test_region_from_credentials_profile(wire, tmp_path):
    (tmp_path / "credentials").write_text("[default]\nregion = ord1\n[other]\nregion = dfw2\n")
    assert vpcloud_client.Configuration().region == "ord1"
    assert vpcloud_client.Configuration(profile="other").region == "dfw2"


def test_region_precedence_is_argument_then_env_then_file(wire, monkeypatch, tmp_path):
    (tmp_path / "credentials").write_text("[default]\nregion = ord1\n")
    monkeypatch.setenv("VPCLOUD_REGION", "iad1")
    explicit = vpcloud_client.Configuration(region="dfw2")
    from_env = vpcloud_client.Configuration()
    assert explicit.region == "dfw2"
    assert from_env.region == "iad1"
    assert explicit._credential_provider._credentials_cache is None
    assert from_env._credential_provider._credentials_cache is None


def test_missing_region_fails_before_any_request(wire):
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret")
    with pytest.raises(ValueError, match="No region set.*VPCLOUD_REGION.*sea1, iad1, dfw2, ord1"):
        list_fleets(config)
    with pytest.raises(ValueError, match="No region set.*VPCLOUD_REGION.*sea1, iad1, dfw2, ord1"):
        with vpcloud_client.ApiClient(config) as api:
            vpcloud_client.AuditAPI(api).get_audit_logs()
    assert wire["requests"] == [] and wire["mints"] == []


def test_observatory_needs_no_region(wire):
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret")
    with vpcloud_client.ApiClient(config) as api:
        vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
        vpcloud_client.LogsAPI(api).query_logs("c-1", LogsQueryRequest(query="error"))
        vpcloud_client.KubernetesAuditAPI(api).get_audit_coverage("c-1")
        vpcloud_client.ClustersAPI(api).resolve_clusters()
    assert config.region is None
    assert [r["url"] for r in wire["requests"]] == [
        IAD1_OBS + "/v1/clusters/c-1/query",
        IAD1_OBS + "/v1/clusters/c-1/logs/query",
        IAD1_OBS + "/v1/clusters/c-1/audit/coverage",
        IAD1_OBS + "/v1/clusters",
    ]


def test_unknown_region_lists_valid_regions(wire, monkeypatch, tmp_path):
    with pytest.raises(ValueError, match=r"Unknown region 'us-east-1' \(from region\).*sea1, iad1, dfw2, ord1"):
        vpcloud_client.Configuration(region="us-east-1")
    monkeypatch.setenv("VPCLOUD_REGION", "sea-1")
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret")
    with pytest.raises(ValueError, match=r"from VPCLOUD_REGION"):
        list_fleets(config)
    monkeypatch.delenv("VPCLOUD_REGION")
    (tmp_path / "credentials").write_text("[default]\nregion = eu-west-1\n")
    with pytest.raises(ValueError, match=r"from credentials profile 'default'"):
        vpcloud_client.Configuration().region
    assert wire["requests"] == [] and wire["mints"] == []


def test_bad_env_region_does_not_break_observatory(wire, monkeypatch):
    monkeypatch.setenv("VPCLOUD_REGION", "iad-1")
    config = vpcloud_client.Configuration(observatory_access_token="obs-jwt")
    query(config)
    assert wire["requests"][0]["auth"] == "Bearer obs-jwt"


def test_region_with_host_picks_the_audience(wire):
    config = vpcloud_client.Configuration(
        client_id="cid", client_secret="secret", region="iad1", host="https://harbor-proxy.internal"
    )
    list_fleets(config)
    assert wire["requests"][0]["url"] == "https://harbor-proxy.internal/v1/fleets"
    assert wire["mints"] == [(PROD, "https://api.iad-1.voltagepark.com/harbor")]
    with pytest.raises(ValueError, match="region or server_index, not both"):
        vpcloud_client.Configuration(region="iad1", server_index=0)


@pytest.mark.parametrize("host", ["https://harbor-proxy.internal", "https://api.beta.iad1.voltagepark.com"])
def test_unrecognized_host_without_region_raises(wire, host):
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret", host=host)
    with pytest.raises(ValueError, match="Can't tell which region .* serves; pass region= with host="):
        list_fleets(config)
    assert wire["requests"] == [] and wire["mints"] == []


def test_explicit_host_ignores_env_region(wire, monkeypatch):
    monkeypatch.setenv("VPCLOUD_REGION", "not-a-region")
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret", host="https://api.dfw2.voltagepark.com")
    list_fleets(config)
    assert config.region is None
    assert wire["mints"] == [(PROD, "https://api.dfw-2.voltagepark.com/harbor")]


def test_uppercase_host_derives_audience_and_ignores_lookalike(wire):
    config = vpcloud_client.Configuration(
        client_id="cid", client_secret="secret", host="https://API.DFW2.VOLTAGEPARK.COM"
    )
    list_fleets(config)
    assert wire["mints"] == [(PROD, "https://api.dfw-2.voltagepark.com/harbor")]
    assert credentials.Auth0TokenManager.region_for_host("https://api.iad1.voltagepark.com.evil.example") is None


def test_region_can_change_after_construction(wire):
    config = vpcloud_client.Configuration(client_id="cid", client_secret="secret", region="sea1")
    list_fleets(config)
    config.region = "ord1"
    assert config.access_token is None
    list_fleets(config)
    assert [r["url"] for r in wire["requests"]] == [
        "https://api.sea1.voltagepark.com/v1/fleets",
        "https://api.ord1.voltagepark.com/v1/fleets",
    ]
    assert wire["mints"] == [
        (PROD, HARBOR_SEA1),
        (PROD, "https://api.ord-1.voltagepark.com/harbor"),
    ]
    config.server_index = 1
    assert config.region is None
    assert config.host == "https://api.iad1.voltagepark.com"
    config.host = "https://harbor.example"
    assert config.region == "ord1"


def test_access_token_assigned_after_construction_keeps_region(wire):
    config = vpcloud_client.Configuration(region="iad1")
    config.access_token = "direct-jwt"
    list_fleets(config)
    assert wire["requests"][0]["url"] == "https://api.iad1.voltagepark.com/v1/fleets"
    assert wire["requests"][0]["auth"] == "Bearer direct-jwt"
    assert wire["mints"] == []


def test_region_without_a_grant_raises_before_any_request(wire):
    """An application granted only another region's API is refused by Auth0;
    the call raises naming the region and audience instead of sending the
    request without a token and failing with a bare 401."""
    iad1 = "https://api.iad-1.voltagepark.com/harbor"
    wire["deny"].add(iad1)
    config = vpcloud_client.Configuration(client_id="cid", client_secret="s3cret-value", region="iad1")
    with pytest.raises(AuthenticationError) as err:
        list_fleets(config)
    message = str(err.value)
    assert message.startswith(f"This client has no access to {iad1} (region iad1). Check that iad1")
    assert "s3cret-value" not in message
    assert (err.value.status_code, err.value.error, err.value.audience) == (403, "access_denied", iad1)
    assert wire["requests"] == []


def test_rejected_client_secret_says_so(wire):
    wire["bad_secret"] = True
    with pytest.raises(AuthenticationError, match="rejected the client credentials") as err:
        list_fleets(vpcloud_client.Configuration(client_id="cid", client_secret="s3cret-value", region="sea1"))
    assert err.value.status_code == 401
    assert "s3cret-value" not in str(err.value)
    with pytest.raises(AuthenticationError, match="rejected the client credentials"):
        query(vpcloud_client.Configuration(client_id="cid", client_secret="s3cret-value"))
    assert wire["requests"] == []


def test_refused_exchange_does_not_fall_back_to_the_credentials_file_token(wire, tmp_path):
    (tmp_path / "credentials").write_text("[default]\naccess_token = file-token\n")
    wire["deny"].add(HARBOR_SEA1)
    with pytest.raises(AuthenticationError, match="region sea1"):
        list_fleets(vpcloud_client.Configuration(client_id="cid", client_secret="secret", region="sea1"))
    assert wire["requests"] == []


def test_missing_and_partial_credentials_fail_before_any_request(wire):
    list_fleets(vpcloud_client.Configuration(access_token="harbor-token", region="sea1"))
    assert wire["mints"] == []
    assert [r["auth"] for r in wire["requests"]] == ["Bearer harbor-token"]

    with pytest.raises(AuthenticationError, match="No credentials for the Voltage Park Cloud API"):
        list_fleets(vpcloud_client.Configuration(region="sea1"))
    with pytest.raises(AuthenticationError, match="client_id is set without client_secret"):
        list_fleets(vpcloud_client.Configuration(client_id="cid", region="sea1"))
    with pytest.raises(AuthenticationError, match="client_secret is set without client_id") as err:
        list_fleets(vpcloud_client.Configuration(client_secret="s3cret-value", region="sea1"))
    assert "s3cret-value" not in str(err.value)

    with pytest.raises(AuthenticationError, match="client_id is set without client_secret"):
        query(vpcloud_client.Configuration(client_id="cid"))
    with pytest.raises(AuthenticationError, match="client_secret is set without client_id") as obs_err:
        query(vpcloud_client.Configuration(client_secret="s3cret-value"))
    assert "s3cret-value" not in str(obs_err.value)

    assert len(wire["requests"]) == 1
    assert wire["mints"] == []


ORD1_OBS = "https://ord1.observatory.voltagepark.com"
SEA1_OBS = "https://sea1.observatory.voltagepark.com"
DFW2_OBS = "https://dfw2.observatory.voltagepark.com"
BETA_OBS = "https://beta.observatory.voltagepark.com"


def obs_config(**kwargs):
    return vpcloud_client.Configuration(client_id="cid", client_secret="secret", **kwargs)


def observatory_urls(wire, config):
    """Send one of each kind of Observatory call and return their URLs:
    per-cluster metrics, logs and audit, resolve_clusters, then org-wide metrics."""
    end = datetime.datetime(2026, 11, 23, tzinfo=datetime.timezone.utc)
    sent = len(wire["requests"])
    with vpcloud_client.ApiClient(config) as api:
        vpcloud_client.MetricsAPI(api).query_metrics("c-1", QueryRequest(query="up"))
        vpcloud_client.LogsAPI(api).query_logs("c-1", LogsQueryRequest(query="error"))
        vpcloud_client.KubernetesAuditAPI(api).get_audit_coverage("c-1")
        vpcloud_client.ClustersAPI(api).resolve_clusters()
        vpcloud_client.MetricsAPI(api).list_metric_names()
        vpcloud_client.MetricsAPI(api).query_org_metrics(QueryRequest(query="up"))
        vpcloud_client.MetricsAPI(api).query_org_metrics_range(QueryRangeRequest(
            query="up", start=end - datetime.timedelta(hours=1), end=end, step="60s"))
    return [r["url"] for r in wire["requests"][sent:]]


def routed(per_cluster, org_wide):
    return [
        per_cluster + "/v1/clusters/c-1/query",
        per_cluster + "/v1/clusters/c-1/logs/query",
        per_cluster + "/v1/clusters/c-1/audit/coverage",
        per_cluster + "/v1/clusters",
        org_wide + "/v1/metric-names",
        org_wide + "/v1/query",
        org_wide + "/v1/query_range",
    ]


@pytest.mark.parametrize("arg,env,region,expected", [
    ("https://arg.example", "https://env.example", "ord1", "https://arg.example"),
    (None, "https://env.example", "ord1", "https://env.example"),
    (None, "https://env.example", None, "https://env.example"),
    (None, None, "ord1", ORD1_OBS),
    (None, None, None, IAD1_OBS),
])
def test_observatory_host_precedence_is_argument_env_region_default(wire, monkeypatch, arg, env, region, expected):
    if env:
        monkeypatch.setenv("VPCLOUD_OBSERVATORY_HOST", env)
    config = obs_config(observatory_host=arg, region=region)
    assert observatory_urls(wire, config) == routed(expected, OBS)


@pytest.mark.parametrize("arg,env,kwargs,expected", [
    ("https://org-arg.example/", "https://org-env.example", {"region": "ord1"}, "https://org-arg.example"),
    (None, "https://org-env.example", {"region": "ord1"}, "https://org-env.example"),
    (None, "https://org-env.example", {"observatory_host": BETA_OBS}, "https://org-env.example"),
    (None, None, {"observatory_host": BETA_OBS}, BETA_OBS),
    (None, None, {"observatory_host": "http://localhost:8080", "observatory_auth0_domain": DEV}, BETA_OBS),
    (None, None, {"region": "ord1"}, OBS),
    (None, None, {"region": "sea1"}, OBS),
    (None, None, {}, OBS),
])
def test_org_host_precedence_is_argument_env_beta_default(wire, monkeypatch, arg, env, kwargs, expected):
    if env:
        monkeypatch.setenv("VPCLOUD_OBSERVATORY_ORG_HOST", env)
    config = obs_config(observatory_org_host=arg, **kwargs)
    assert observatory_urls(wire, config) == routed(config.observatory_host, expected)


@pytest.mark.parametrize("region,per_cluster", [
    ("ord1", ORD1_OBS),
    ("iad1", IAD1_OBS),
    ("sea1", SEA1_OBS),
    ("dfw2", DFW2_OBS),
])
def test_region_picks_the_endpoint_for_unplaced_clusters(wire, region, per_cluster):
    """A cluster no region lists goes to the region's endpoint; org-wide
    metrics always go to the org-wide endpoint."""
    assert observatory_urls(wire, obs_config(region=region)) == routed(per_cluster, OBS)


def test_one_observatory_token_for_every_regional_endpoint(wire):
    config = obs_config(region="ord1")
    observatory_urls(wire, config)
    config.region = "iad1"
    observatory_urls(wire, config)
    assert wire["mints"] == [(PROD, OBS)]
    assert {r["auth"] for r in wire["requests"]} == {f"Bearer tok[{PROD}|{OBS}]"}


def test_env_and_credentials_file_region_pick_the_observability_endpoint(wire, monkeypatch, tmp_path):
    monkeypatch.setenv("VPCLOUD_REGION", " ORD1 ")
    assert obs_config().observatory_host == ORD1_OBS
    monkeypatch.delenv("VPCLOUD_REGION")
    (tmp_path / "credentials").write_text("[default]\nregion = ord1\n")
    assert observatory_urls(wire, obs_config()) == routed(ORD1_OBS, OBS)


@pytest.mark.parametrize("source", ["env", "file"])
def test_unknown_env_or_file_region_uses_the_default_endpoint(wire, monkeypatch, tmp_path, source):
    if source == "env":
        monkeypatch.setenv("VPCLOUD_REGION", "ord-1")
    else:
        (tmp_path / "credentials").write_text("[default]\nregion = eu-west-1\n")
    config = obs_config()
    assert observatory_urls(wire, config) == routed(IAD1_OBS, OBS)
    assert wire["mints"] == [(PROD, OBS)]
    with pytest.raises(ValueError, match="Unknown region"):
        config.region


def test_org_wide_host_skips_a_regional_endpoint_without_org_metrics(wire):
    config = obs_config(region="sea1")
    assert (config.observatory_host, config.observatory_org_host) == (SEA1_OBS, OBS)


@pytest.mark.parametrize("region,override,per_cluster", [
    ("ord1", "https://observatory.voltagepark.com/", ORD1_OBS),
    ("sea1", "https://proxy.example/", "https://proxy.example"),
    (None, "http://localhost:8080", "http://localhost:8080"),
])
def test_observatory_host_does_not_move_org_wide_calls(wire, region, override, per_cluster):
    """The org-wide endpoint serves no cluster, so as observatory_host it reads as unset."""
    config = obs_config(region=region, observatory_host=override)
    assert observatory_urls(wire, config) == routed(per_cluster, OBS)


def test_org_host_moves_only_org_wide_calls(wire):
    config = obs_config(region="sea1", observatory_host="http://localhost:8080", observatory_org_host="http://localhost:8081/")
    assert observatory_urls(wire, config) == routed("http://localhost:8080", "http://localhost:8081")
    assert wire["mints"] == [(PROD, OBS)]


def test_observatory_host_follows_later_changes(wire):
    config = obs_config(region="sea1")
    assert config.observatory_host == SEA1_OBS
    config.region = "ord1"
    assert (config.observatory_host, config.observatory_org_host) == (ORD1_OBS, OBS)
    config.observatory_host = "https://proxy.example/"
    assert (config.observatory_host, config.observatory_org_host) == ("https://proxy.example", OBS)
    config.observatory_org_host = "https://proxy.example/"
    assert config.observatory_org_host == "https://proxy.example"
    config.observatory_org_host = None
    assert config.observatory_org_host == OBS
    config.observatory_host = None
    assert config.observatory_host == ORD1_OBS
    config.server_index = 1
    assert config.observatory_host == IAD1_OBS


def test_regional_api_host_picks_the_observability_endpoint(wire, monkeypatch):
    monkeypatch.setenv("VPCLOUD_REGION", "iad1")
    assert obs_config(host="https://api.ord1.voltagepark.com").observatory_host == ORD1_OBS
    assert obs_config(host="https://harbor-proxy.internal").observatory_host == IAD1_OBS


def test_beta_endpoint_keeps_the_dev_tenant_with_a_region(wire):
    beta = "https://beta.observatory.voltagepark.com"
    assert observatory_urls(wire, obs_config(region="ord1", observatory_host=beta)) == routed(beta, beta)
    assert wire["mints"] == [(DEV, OBS)]


def test_beta_from_the_environment_keeps_org_wide_calls_on_beta(wire, monkeypatch):
    monkeypatch.setenv("VPCLOUD_OBSERVATORY_HOST", BETA_OBS)
    assert observatory_urls(wire, obs_config()) == routed(BETA_OBS, BETA_OBS)
    monkeypatch.delenv("VPCLOUD_OBSERVATORY_HOST")
    monkeypatch.setenv("VPCLOUD_OBSERVATORY_AUTH0_DOMAIN", DEV)
    assert obs_config(observatory_host="http://localhost:8080").observatory_org_host == BETA_OBS
    monkeypatch.setenv("VPCLOUD_OBSERVATORY_ORG_HOST", "http://localhost:8081")
    assert obs_config(observatory_host="http://localhost:8080").observatory_org_host == "http://localhost:8081"
    assert {mint[0] for mint in wire["mints"]} == {DEV}
