# coding: utf-8

"""
    Where each Observability request (metrics, logs, audit) is sent.

    A cluster's metrics, logs and audit events live in one region, and only that
    region's endpoint, `https://<region>.observatory.voltagepark.com`, serves
    them. Org-wide metrics are served at `https://observatory.voltagepark.com`
    by any of several regions.

    - Per-cluster calls (metrics or logs with a cluster ID, `tail`, `watch` with
      a cluster, and every audit call) go to the endpoint of the cluster's
      region, never to `https://observatory.voltagepark.com`. The SDK learns a
      cluster's region by asking every region's endpoint for its clusters (each
      lists only the clusters it serves), or from a request that an endpoint
      refused as misdirected, naming the right one. It remembers the answer for
      PLACEMENT_TTL seconds, in `Configuration.observatory_placements`.
    - An org-wide query, or the opening of an org-wide `watch`, that can't reach
      `https://observatory.voltagepark.com` (a connection or TLS error, HTTP 502,
      503 or 504, or `unavailable`) is retried once at another region's
      endpoint. No other error is retried there.
    - `org_metrics` runs an org-wide query at one region's endpoint and labels
      the result with the region.

    `observatory_host` (or `VPCLOUD_OBSERVATORY_HOST`), for example a proxy,
    sends every per-cluster call to that host instead, and `observatory_org_host`
    (or `VPCLOUD_OBSERVATORY_ORG_HOST`) every org-wide call; neither is then
    retried elsewhere.

    Usage:

        import vpcloud_client
        from vpcloud_client.models.query_request import QueryRequest
        from vpcloud_client.routing import org_metrics, resolve_clusters

        configuration = vpcloud_client.Configuration()
        with vpcloud_client.ApiClient(configuration) as api_client:
            for cluster in resolve_clusters(api_client).clusters:
                print(cluster.cluster_id, cluster.site, cluster.endpoint)
            result = org_metrics(api_client, QueryRequest(query="up"), region="ord1")
            print(result.region, result.decode().series())
"""  # noqa: E501

from __future__ import annotations

import contextvars
import json
import random
import ssl
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple
from urllib.parse import urlparse

import urllib3

from vpcloud_client.credentials import OBSERVATORY_DEFAULT_HOST, OBSERVATORY_ORG_WATCH_SITES, OBSERVATORY_REGIONS

__all__ = (
    "FAILOVER_STATUSES",
    "MISDIRECTED_REASON",
    "PLACEMENT_TTL",
    "ClusterPlacement",
    "Misdirect",
    "OrgMetricsResult",
    "PlacementCache",
    "RegionError",
    "ResolveResult",
    "misdirect_hint",
    "org_metrics",
    "resolve_clusters",
)

MISDIRECTED_REASON = "misdirected"
"""ErrorInfo reason of the error an endpoint answers for a cluster another
region serves. Its metadata names that region's endpoint."""

HOME_ENDPOINT_HEADER = "X-Observatory-Home-Endpoint"
REGION_HINT_HEADER = "X-Observatory-Region-Hint"
REALM_HEADER = "X-Observatory-Realm"
"""Names the region that answered a response."""

PLACEMENT_TTL = 300.0
"""Seconds a cluster's region is remembered. A cluster rarely moves, and a
misdirected answer corrects a stale entry in one request."""

RESOLVE_INTERVAL = 30.0
"""Fewest seconds between two rounds of asking every region for its clusters,
so a cluster no region lists doesn't cost a round on every call."""

RESOLVE_PROCEDURE = "/observatory.v1.ObservatoryService/ResolveClusters"
"""The Connect procedure that lists the clusters a region's catalog sees.
Discovery calls it rather than REST GET /v1/clusters, which can answer 500."""

RESOLVE_TIMEOUT = (5.0, 10.0)
"""(connect, read) seconds for each region's list of clusters."""

FAILOVER_STATUSES = frozenset({502, 503, 504})
"""HTTP statuses after which an org-wide call is retried at another region."""

_UNAVAILABLE = ("unavailable", 14)

_CONNECTION_ERRORS: Tuple[type, ...] = (
    urllib3.exceptions.NewConnectionError,
    urllib3.exceptions.ConnectTimeoutError,
    urllib3.exceptions.SSLError,
    urllib3.exceptions.ProtocolError,
    urllib3.exceptions.ProxyError,
    ssl.SSLError,
    ConnectionError,
)

_choice: Callable[[List[str]], str] = random.choice

_org_host_override: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "vpcloud_observatory_org_host", default=None
)


@dataclass(frozen=True)
class ClusterPlacement:
    """Where one cluster's per-cluster calls go.

    Attributes:
        cluster_id: the cluster.
        endpoint: its region's endpoint.
        site: its region, when known.
        source: "resolve" (a region listed it) or "misdirect" (an endpoint
            named it in a misdirected answer).
        placed_at: time.monotonic() when it was learned.
    """

    cluster_id: str
    endpoint: str
    site: str = ""
    source: str = ""
    placed_at: float = 0.0


class PlacementCache:
    """Each cluster's region, remembered for `ttl` seconds. Thread-safe."""

    def __init__(self, ttl: float = PLACEMENT_TTL, clock: Callable[[], float] = time.monotonic) -> None:
        self.ttl = ttl
        self._clock = clock
        self._lock = threading.Lock()
        self._placements: Dict[str, ClusterPlacement] = {}
        self._resolve_lock = threading.Lock()
        self._resolved_at: Optional[float] = None

    def __deepcopy__(self, memo: Dict[int, Any]) -> "PlacementCache":
        return PlacementCache(self.ttl, self._clock)

    def get(self, cluster_id: str) -> Optional[ClusterPlacement]:
        """The cluster's placement, or None if unknown or older than ttl."""
        with self._lock:
            placement = self._placements.get(cluster_id)
            if placement is None or self._clock() - placement.placed_at >= self.ttl:
                return None
            return placement

    def put(self, cluster_id: str, endpoint: str, site: str = "", source: str = "") -> ClusterPlacement:
        placement = ClusterPlacement(cluster_id, endpoint.rstrip("/"), site, source, self._clock())
        with self._lock:
            self._placements[cluster_id] = placement
        return placement

    def drop(self, cluster_id: str) -> None:
        with self._lock:
            self._placements.pop(cluster_id, None)

    def clear(self) -> None:
        with self._lock:
            self._placements.clear()
            self._resolved_at = None

    def entries(self) -> Tuple[ClusterPlacement, ...]:
        """The placements younger than ttl, by cluster ID."""
        now = self._clock()
        with self._lock:
            fresh = [p for p in self._placements.values() if now - p.placed_at < self.ttl]
        return tuple(sorted(fresh, key=lambda p: p.cluster_id))

    def _resolve_due(self) -> bool:
        return self._resolved_at is None or self._clock() - self._resolved_at >= RESOLVE_INTERVAL

    def _mark_resolved(self) -> None:
        self._resolved_at = self._clock()


@dataclass(frozen=True)
class RegionError:
    """One region's endpoint couldn't list its clusters."""

    endpoint: str
    error: Exception


@dataclass(frozen=True)
class ResolveResult:
    """Your clusters as every region's endpoint lists them.

    Attributes:
        clusters: ObservatoryV1ResolvedCluster models, one per cluster, by
            cluster ID.
        failed: the regions that couldn't answer. Their clusters are missing
            unless another region listed them.
    """

    clusters: Tuple[Any, ...] = ()
    failed: Tuple[RegionError, ...] = ()


@dataclass(frozen=True)
class Misdirect:
    """The endpoint (and region) a misdirected answer names."""

    endpoint: str
    site: str = ""


@dataclass(frozen=True)
class OrgMetricsResult:
    """An org-wide query's response and the region that answered it.

    Attributes:
        region: the region asked, or None for https://observatory.voltagepark.com.
        response: the QueryResponse or QueryRangeResponse.
    """

    region: Optional[str]
    response: Any

    def decode(self) -> Any:
        """The response as `vpcloud_client.results.decode_result` decodes it."""
        from vpcloud_client.results import decode_result

        return decode_result(self.response)


@dataclass(frozen=True)
class Route:
    """How ApiClient sends one Observatory request.

    kind is "cluster" or "org". routed: a per-cluster request placed by this
    module, so a misdirected answer re-places it. fail_over: an org-wide
    request to https://observatory.voltagepark.com, retried once at another
    region when that can't answer.
    """

    kind: str
    host: str
    cluster_id: str = ""
    routed: bool = False
    fail_over: bool = False


class RoutedUrl(str):
    """A request URL carrying its Route, from ApiClient.param_serialize to
    call_api, which re-sends its path to another host when the Route says so."""

    observatory_route: Route
    observatory_path: str

    def __new__(cls, url: str, route: Route) -> "RoutedUrl":
        value = super().__new__(cls, url)
        value.observatory_route = route
        value.observatory_path = url[len(route.host):]
        return value


def regional_endpoint(endpoint: str, site: str = "") -> Optional[str]:
    """The endpoint in OBSERVATORY_REGIONS for a cluster a server placed at
    endpoint in site, or None. The Observatory token goes only to those
    endpoints, so any other host named in a response is replaced by site's
    endpoint, or refused when site isn't a region either.
    https://observatory.voltagepark.com never serves a cluster: it means
    site's endpoint, or iad1's."""
    for region in OBSERVATORY_REGIONS.values():
        if same_host(endpoint, region.host):
            return region.host
    named = OBSERVATORY_REGIONS.get(site.strip().lower())
    if named is not None:
        return named.host
    if same_host(endpoint, OBSERVATORY_DEFAULT_HOST):
        return OBSERVATORY_REGIONS["iad1"].host
    return None


_DEFAULT_PORTS = {"https": 443, "http": 80}


def _origin(url: str) -> Tuple[str, str, Optional[int]]:
    parts = urlparse(url.strip())
    scheme = parts.scheme.lower()
    try:
        port = parts.port
    except ValueError:
        return scheme, "", None
    return scheme, (parts.hostname or "").lower(), port or _DEFAULT_PORTS.get(scheme)


def same_host(a: str, b: str) -> bool:
    """Whether a and b name the same scheme, host and port, a scheme's
    default port included or not."""
    return _origin(a) == _origin(b)


def is_org_endpoint(host: str) -> bool:
    """Whether host is https://observatory.voltagepark.com."""
    return same_host(host, OBSERVATORY_DEFAULT_HOST)


def pool_endpoints() -> List[str]:
    """Every region endpoint that lists its clusters for placement."""
    return [endpoint.host for endpoint in OBSERVATORY_REGIONS.values() if endpoint.pool]


def cluster_host(config: Any, cluster_id: str, api_client: Any = None, request_auth: Any = None) -> str:
    """Where a per-cluster call for cluster_id goes.

    observatory_host when set (see Configuration.observatory_host), else the
    cluster's remembered region. An unknown cluster has every region asked for
    its clusters, at most every RESOLVE_INTERVAL seconds; a cluster no region
    lists goes to the default regional endpoint, which names the right one if
    it can. request_auth is the call's _request_auth, whose token, when it
    sets the Authorization header, also asks the regions.

    Asking takes up to RESOLVE_TIMEOUT (15 s in all) when a region is slow,
    whatever the call's _request_timeout, and other calls for unplaced
    clusters on the same configuration wait for it.
    """
    if not config._observatory_routes_clusters():
        return config.observatory_host
    cache: PlacementCache = config.observatory_placements
    placement = cache.get(cluster_id)
    if placement is None:
        with cache._resolve_lock:
            placement = cache.get(cluster_id)
            if placement is None and cache._resolve_due():
                try:
                    _resolve(config, api_client, request_auth)
                finally:
                    cache._mark_resolved()
                placement = cache.get(cluster_id)
    return placement.endpoint if placement is not None else config.observatory_host


def place(config: Any, cluster_id: str, hint: Misdirect) -> Optional[str]:
    """Remember the region a misdirected answer named; returns its endpoint,
    or None when the answer names no region (see regional_endpoint)."""
    endpoint = regional_endpoint(hint.endpoint, hint.site)
    if endpoint is not None:
        config.observatory_placements.put(cluster_id, endpoint, hint.site, "misdirect")
    return endpoint


def resolve_clusters(client: Any) -> ResolveResult:
    """List your clusters from every region's endpoint, and remember where each
    one is. `client` is a vpcloud_client ApiClient or Configuration.

    `ClustersAPI.resolve_clusters()` asks one endpoint, which lists only the
    clusters its region serves. So does this when observatory_host is set or
    the configuration targets beta: it asks observatory_host only, and
    remembers nothing.
    """
    from vpcloud_client.models.observatory_v1_resolved_cluster import ObservatoryV1ResolvedCluster

    config, api_client = _clients(client)
    merged, failed = _resolve(config, api_client)
    clusters = tuple(
        ObservatoryV1ResolvedCluster.from_dict(merged[cluster_id]) for cluster_id in sorted(merged)
    )
    return ResolveResult(clusters=clusters, failed=tuple(failed))


def _resolve(
    config: Any, api_client: Any, request_auth: Any = None
) -> Tuple[Dict[str, Dict[str, Any]], List[RegionError]]:
    """Ask every region for its clusters and remember each one's endpoint.
    A cluster two regions list keeps the entry of the region that serves it."""
    _, api_client = _clients(api_client or config)
    authorization = _authorization(config, request_auth)
    if authorization is None:
        return {}, []
    routed = config._observatory_routes_clusters()
    endpoints = pool_endpoints() if routed else [config.observatory_host]
    with ThreadPoolExecutor(max_workers=len(endpoints)) as pool:
        answers = list(pool.map(lambda endpoint: _list_clusters(api_client, endpoint, authorization), endpoints))

    merged: Dict[str, Dict[str, Any]] = {}
    serving: Dict[str, bool] = {}
    failed: List[RegionError] = []
    for endpoint, answer in zip(endpoints, answers):
        if isinstance(answer, Exception):
            failed.append(RegionError(endpoint, answer))
            continue
        for cluster in answer:
            cluster_id = str(cluster.get("clusterId") or cluster.get("cluster_id") or "")
            if not cluster_id:
                continue
            site = str(cluster.get("site") or "")
            home = regional_endpoint(str(cluster.get("endpoint") or endpoint), site) or endpoint
            own = same_host(home, endpoint)
            if cluster_id in merged and (serving[cluster_id] or not own):
                continue
            merged[cluster_id] = dict(cluster, endpoint=home)
            serving[cluster_id] = own
    if routed:
        cache: PlacementCache = config.observatory_placements
        for cluster_id, cluster in merged.items():
            cache.put(cluster_id, cluster["endpoint"], str(cluster.get("site") or ""), "resolve")
    return merged, failed


def _authorization(config: Any, request_auth: Any) -> Optional[str]:
    """The Authorization header for asking the regions: request_auth's when it
    sets that header, None when it authenticates some other way, else the
    configuration's Observatory token."""
    if request_auth:
        if request_auth.get("in") == "header" and str(request_auth.get("key") or "").lower() == "authorization":
            return str(request_auth.get("value") or "")
        return None
    return config.auth_settings(service="observatory")["bearerAuth"]["value"]


def _list_clusters(api_client: Any, endpoint: str, authorization: str) -> Any:
    from vpcloud_client.exceptions import ApiException

    try:
        response = api_client.rest_client.request(
            "POST",
            endpoint + RESOLVE_PROCEDURE,
            headers={
                "Accept": "application/json",
                "Authorization": authorization,
                "Connect-Protocol-Version": "1",
                "Content-Type": "application/json",
                "User-Agent": api_client.user_agent,
            },
            body={},
            _request_timeout=RESOLVE_TIMEOUT,
        )
        data = response.read() or b""
        if not 200 <= response.status <= 299:
            raise ApiException.from_response(http_resp=response, body=data.decode("utf-8", "replace"), data=None)
        body = json.loads(data or b"{}")
        clusters = body.get("clusters") if isinstance(body, dict) else None
        return [c for c in clusters or [] if isinstance(c, dict)]
    except Exception as e:
        return e


def misdirect_hint(body: Any, headers: Optional[Mapping[str, Any]] = None) -> Optional[Misdirect]:
    """The endpoint a misdirected error names, or None for any other answer.

    body is an error response's JSON (bytes, str or dict): the REST
    google.rpc.Status, or a Connect error. The ErrorInfo reason "misdirected"
    is what identifies it; the X-Observatory-Home-Endpoint and
    X-Observatory-Region-Hint headers fill in what its metadata lacks.
    """
    if isinstance(body, (bytes, str)):
        try:
            body = json.loads(body or "null")
        except ValueError:
            return None
    if not isinstance(body, dict):
        return None
    info = _error_info(body.get("details"))
    if info is None or str(info.get("reason") or "") != MISDIRECTED_REASON:
        return None
    metadata = info.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    endpoint = str(metadata.get("endpoint") or _header(headers, HOME_ENDPOINT_HEADER))
    site = str(metadata.get("region_hint") or _header(headers, REGION_HINT_HEADER))
    return Misdirect(endpoint.rstrip("/"), site) if endpoint else None


def _error_info(details: Any) -> Optional[Dict[str, Any]]:
    """The first google.rpc.ErrorInfo of an error's details: REST's
    {"@type": ..., "reason": ...} or Connect's {"type", "value", "debug"}."""
    if not isinstance(details, list):
        return None
    for detail in details:
        if not isinstance(detail, dict):
            continue
        if isinstance(detail.get("debug"), dict) and "reason" in detail["debug"]:
            return detail["debug"]
        if "reason" in detail:
            return detail
    return None


def _header(headers: Optional[Mapping[str, Any]], name: str) -> str:
    if not headers:
        return ""
    value = headers.get(name)
    if value is None:
        value = headers.get(name.lower())
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ""
    return str(value or "")


def merged_headers(*sources: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """Headers and Connect trailers in one mapping with lower-case names; the
    first source naming a header wins."""
    merged: Dict[str, Any] = {}
    for source in sources:
        for name, value in (source or {}).items():
            merged.setdefault(str(name).lower(), value)
    return merged


def answering_realm(headers: Optional[Mapping[str, Any]]) -> str:
    """The region X-Observatory-Realm says answered, or ""."""
    return _header(headers, REALM_HEADER).strip()


def fails_over(status: Optional[int], code: Any = None) -> bool:
    """Whether an org-wide call's failure is retried at another region:
    HTTP 502, 503 or 504, or the error code `unavailable` on any status but a
    4xx. status None is a failure with no HTTP answer, judged by code alone."""
    if status in FAILOVER_STATUSES:
        return True
    if status is not None and 400 <= status <= 499:
        return False
    if isinstance(code, str):
        code = code.strip().lower()
    return code in _UNAVAILABLE


def response_fails_over(status: int, data: Any) -> bool:
    """fails_over for a REST response and its body."""
    if 200 <= status <= 299:
        return False
    return fails_over(status, _error_code(data))


def exception_fails_over(exc: BaseException) -> bool:
    """Whether an exception from sending an org-wide call is retried at another
    region: a connection or TLS error, or an ApiException whose status would be.
    A read timeout is not: the region may still be answering."""
    from vpcloud_client.exceptions import ApiException

    if isinstance(exc, ApiException) and exc.status:
        return response_fails_over(exc.status, exc.body)
    seen = set()
    stack: List[Any] = [exc]
    found = False
    while stack:
        err = stack.pop()
        if not isinstance(err, BaseException) or id(err) in seen:
            continue
        seen.add(id(err))
        if isinstance(err, urllib3.exceptions.ReadTimeoutError):
            return False
        if isinstance(err, _CONNECTION_ERRORS):
            found = True
        stack.extend([err.__cause__, err.__context__, getattr(err, "reason", None)])
    return found


def _error_code(data: Any) -> Any:
    if isinstance(data, (bytes, str)):
        try:
            data = json.loads(data or "null")
        except ValueError:
            return None
    return data.get("code") if isinstance(data, dict) else None


def failover_host(exclude_site: str = "", watch: bool = False) -> Optional[str]:
    """Another region's endpoint for an org-wide call that
    https://observatory.voltagepark.com couldn't answer: one of the regions
    that serve org-wide queries, or org-wide watches when watch is set,
    other than exclude_site (the region that answered, when it said)."""
    exclude = exclude_site.strip().lower()
    candidates = [
        endpoint.host
        for site, endpoint in OBSERVATORY_REGIONS.items()
        if endpoint.pool
        and (site in OBSERVATORY_ORG_WATCH_SITES if watch else endpoint.org_metrics)
        and site != exclude
    ]
    return _choice(candidates) if candidates else None


def org_host(config: Any) -> Tuple[str, bool]:
    """(host, fail_over) for an org-wide call: org_metrics's region if one is
    being asked, else observatory_org_host, which fails over when it is
    https://observatory.voltagepark.com."""
    pinned = _org_host_override.get()
    if pinned:
        return pinned, False
    host = config.observatory_org_host
    return host, is_org_endpoint(host)


def org_metrics(client: Any, request: Any, *, region: Optional[str] = None, **kwargs: Any) -> OrgMetricsResult:
    """Run an org-wide query, at one region's endpoint if region is given.

    Args:
        client: a vpcloud_client ApiClient or Configuration.
        request: a QueryRequest (instant query) or QueryRangeRequest.
        region: the region to ask, e.g. "ord1". Without one, the query goes
            to observatory_org_host (https://observatory.voltagepark.com by
            default), as query_org_metrics does.
        kwargs: passed to query_org_metrics or query_org_metrics_range, e.g.
            _request_timeout.

    Returns an OrgMetricsResult whose region is the region asked (None without
    one). A query sent to a region isn't retried at another.
    """
    from vpcloud_client.api.metrics_api import MetricsAPI
    from vpcloud_client.models.query_range_request import QueryRangeRequest
    from vpcloud_client.models.query_request import QueryRequest

    config, api_client = _clients(client)
    host = None
    name = None
    if region is not None:
        name = region.strip().lower()
        endpoint = OBSERVATORY_REGIONS.get(name)
        if endpoint is None or not endpoint.pool:
            valid = ", ".join(site for site, e in OBSERVATORY_REGIONS.items() if e.pool)
            raise ValueError(f"Unknown region {region!r} for org-wide metrics. Valid regions: {valid}.")
        if config._observatory_targets_beta():
            raise ValueError("region= names a production endpoint, but this configuration targets beta.")
        host = endpoint.host
    call: Callable[..., Any]
    if isinstance(request, QueryRangeRequest):
        call = MetricsAPI(api_client).query_org_metrics_range
    elif isinstance(request, QueryRequest):
        call = MetricsAPI(api_client).query_org_metrics
    else:
        raise TypeError(f"expected a QueryRequest or QueryRangeRequest, got {type(request).__name__}")
    token = _org_host_override.set(host)
    try:
        response = call(request, **kwargs)
    finally:
        _org_host_override.reset(token)
    return OrgMetricsResult(region=name, response=response)


def _clients(client: Any) -> Tuple[Any, Any]:
    from vpcloud_client.api_client import ApiClient
    from vpcloud_client.configuration import Configuration

    if isinstance(client, ApiClient):
        return client.configuration, client
    if isinstance(client, Configuration):
        return client, ApiClient(client)
    raise TypeError(f"expected a vpcloud_client ApiClient or Configuration, got {type(client).__name__}")
