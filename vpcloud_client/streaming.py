# coding: utf-8

"""
    Live metrics (Watch) and log (Tail) streams from the Observatory APIs.

    Watch re-evaluates PromQL every step and pushes what is new; Tail pushes
    log lines as they arrive. Both are long-lived server streams, which the
    generated REST methods can't hold open, so this module speaks the Connect
    protocol (https://connectrpc.com/docs/protocol) over httpx: HTTP/1.1, JSON,
    no compression. A stream for one cluster goes to the cluster's regional
    endpoint, as the other per-cluster methods do (see routing.py), and an
    org-wide watch to `Configuration.observatory_org_host`, with the same
    Observatory token as the other Observatory methods.

    Usage:

        import vpcloud_client
        from vpcloud_client.streaming import watch

        config = vpcloud_client.Configuration()  # VPCLOUD_CLIENT_ID / VPCLOUD_CLIENT_SECRET
        with watch(config, "sum(rate(node_cpu_seconds_total[5m]))", cluster_id="<cluster id>", step="30s", reconnect=True) as stream:
            for event in stream:
                for series in event.series():
                    print(series.labels, [(s.time, s.value) for s in series.samples])

    Iterate inside `with` (or `async with` for awatch/atail): leaving the
    block, for example with `break`, closes the HTTP stream. To stop a loop
    running in another thread, call `stream.close()`; the loop ends cleanly.
"""  # noqa: E501

from __future__ import annotations

import asyncio
import datetime
import email.utils
import json
import math
import random
import re
import socket
import struct
import sys
import threading
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, AsyncGenerator, AsyncIterator, Callable, Dict, Generator, Generic, Iterator, List, Optional, Tuple, TypeVar, Union

import httpx

from vpcloud_client._timestamps import rfc3339
from vpcloud_client._validation import nonblank as _nonblank
from vpcloud_client.durations import Duration, to_duration_seconds
from vpcloud_client.results import Series, _decode_json_bytes, to_series

__all__ = (
    "DEFAULT_CONNECT_TIMEOUT",
    "DEFAULT_READ_TIMEOUT",
    "AsyncServerStream",
    "ConnectError",
    "ServerStream",
    "TailEvent",
    "WatchEvent",
    "atail",
    "awatch",
    "tail",
    "watch",
)

WATCH_PROCEDURE = "/observatory.v1.MetricsService/Watch"
TAIL_PROCEDURE = "/observatory.v1.LogsService/Tail"

DEFAULT_READ_TIMEOUT = 60.0
"""Seconds without any bytes from the server before the stream is presumed
dead. The server sends a heartbeat about every 15s, so this only trips on a
broken connection."""

DEFAULT_CONNECT_TIMEOUT = 10.0
"""Seconds allowed to connect and send the request."""

DEFAULT_RECONNECT_BACKOFF = 0.5
"""Least delay before any reconnect, plus up to half again of jitter. It
doubles with each consecutive failed reconnect, up to MAX_RECONNECT_BACKOFF."""

MAX_RECONNECT_BACKOFF = 30.0
"""Longest delay before a reconnect, jitter included, unless reconnect_backoff
or the server's Retry-After is longer."""

MAX_MESSAGE_BYTES = 64 << 20
"""Largest single stream message accepted. Guards against reading a non-Connect
body (for example a proxy's HTML page) as a gigantic length prefix."""

RECONNECT_CODES = frozenset({"unavailable"})
"""Connect codes after which reconnect=True resumes from the last cursor. The
server ends a stream with unavailable when a replica drains; broken
connections and read timeouts surface as unavailable too."""

_TOKEN_EXPIRED = "caller access token expired; reopen the stream with a fresh token"
_TOKEN_EXPIRED_REASON = "token_expired"
_ERROR_DOMAIN = "observatory.voltagepark.com"
_ERROR_INFO_TYPES = frozenset({"google.rpc.ErrorInfo", "type.googleapis.com/google.rpc.ErrorInfo"})


def _is_token_expired(err: "ConnectError") -> bool:
    if err.code != "unauthenticated":
        return False
    for detail in err.details:
        if not isinstance(detail, dict):
            continue
        detail_type = detail["type"] if "type" in detail else detail.get("@type")
        if detail_type is not None and detail_type not in _ERROR_INFO_TYPES:
            continue
        info = detail.get("debug") if isinstance(detail.get("debug"), dict) else detail
        if info.get("reason") == _TOKEN_EXPIRED_REASON and info.get("domain") == _ERROR_DOMAIN:
            return True
    return err.message == _TOKEN_EXPIRED

_DATA_KINDS = frozenset({"samples", "change", "line"})
"""Event kinds that deliver data. An attempt that ends in an error counts
toward max_reconnect_attempts unless it yielded one of these, or kept
receiving messages for at least read_timeout."""

_clock = time.monotonic

WATCH_MODES = {"samples": "WATCH_MODE_SAMPLES", "changes": "WATCH_MODE_CHANGES"}

_FLAG_COMPRESSED = 0x01
_FLAG_END_STREAM = 0x02
_ENVELOPE = struct.Struct(">BI")

# Codes for HTTP statuses that arrive without a Connect error body, as from a
# proxy or load balancer. Connect's own table
# (https://connectrpc.com/docs/protocol#http-to-error-code), except that 400
# and 429 take the codes Connect servers send them for: 429 is a rate limit,
# which reconnecting at once would only prolong.
_HTTP_STATUS_CODES = {
    400: "invalid_argument",
    401: "unauthenticated",
    403: "permission_denied",
    404: "unimplemented",
    429: "resource_exhausted",
    502: "unavailable",
    503: "unavailable",
    504: "unavailable",
}


class ConnectError(Exception):
    """A stream error, from the server or from a broken connection.

    Attributes:
        code: the Connect code as sent, for example "unauthenticated",
            "permission_denied", "invalid_argument", "resource_exhausted" or
            "unavailable". See https://connectrpc.com/docs/protocol#error-codes.
        message: the server's error message.
        details: the error's `details` list as sent.
        metadata: trailers from the end-of-stream message, if any.
        http_status: the HTTP status when the error came from a non-200
            response; None for errors sent on the stream itself.
        retry_after: seconds from the non-200 response's Retry-After header,
            or None. Wait at least this long before opening the stream again;
            reconnect=True does.
    """

    def __init__(
        self,
        code: str,
        message: str = "",
        *,
        details: Optional[List[Any]] = None,
        metadata: Optional[Mapping[str, List[str]]] = None,
        http_status: Optional[int] = None,
        retry_after: Optional[float] = None,
    ) -> None:
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code
        self.message = message
        self.details = details or []
        self.metadata = dict(metadata or {})
        self.http_status = http_status
        self.retry_after = retry_after


@dataclass(frozen=True)
class WatchEvent:
    """One Watch message.

    kind is "samples", "change", "heartbeat", or "unknown" (an event type newer
    than this SDK; inspect `raw`).

    Attributes:
        kind: which event this is.
        cursor: resume token covering everything sent so far. Pass it as
            `cursor=` to resume.
        name: the query the event belongs to (samples and change).
        result_type: Prometheus resultType, normally "matrix" (samples).
        result: the decoded Prometheus `data.result` list (samples).
        time: evaluation time of the change (change).
        appeared: series that started matching, as Prometheus vector entries
            {"metric": {...}, "value": [t, "v"]} (change).
        disappeared: label sets of series that stopped matching (change).
        raw: the message as received.
    """

    kind: str
    cursor: str
    name: str = ""
    result_type: str = ""
    result: Any = None
    time: Optional[datetime.datetime] = None
    appeared: List[Any] = field(default_factory=list)
    disappeared: List[Any] = field(default_factory=list)
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def is_heartbeat(self) -> bool:
        return self.kind == "heartbeat"

    def series(self) -> List[Series]:
        """A samples event's result as typed Series (see results.to_series);
        [] for other events."""
        if self.kind != "samples" or not self.result:
            return []
        return to_series(self.result_type, self.result)


@dataclass(frozen=True)
class TailEvent:
    """One Tail message.

    Attributes:
        kind: "line", "heartbeat", or "unknown" (inspect `raw`).
        cursor: inclusive resume timestamp. Heartbeats can advance it even
            when skipped. Empty until the server has a resume point.
        line: the decoded log line, normally a dict of fields (`_time`,
            `_msg`, `_stream`, ...).
        raw: the message as received.
    """

    kind: str
    cursor: str
    line: Any = None
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def is_heartbeat(self) -> bool:
        return self.kind == "heartbeat"


E = TypeVar("E", WatchEvent, TailEvent)
Queries = Union[str, List[str], Mapping[str, str]]


def watch(
    client: Any,
    queries: Optional[Queries] = None,
    *,
    cluster_id: Optional[str] = None,
    step: Optional[Duration] = None,
    mode: str = "samples",
    cursor: str = "",
    include_heartbeats: bool = False,
    reconnect: bool = False,
    max_reconnect_attempts: int = 5,
    reconnect_backoff: float = DEFAULT_RECONNECT_BACKOFF,
    read_timeout: Optional[float] = DEFAULT_READ_TIMEOUT,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    headers: Optional[Mapping[str, str]] = None,
    http: Optional[httpx.Client] = None,
) -> ServerStream[WatchEvent]:
    """Open a Watch stream. Iterate the result to receive WatchEvents.

    Args:
        client: a `vpcloud_client.ApiClient` or `Configuration`. The stream
            goes to cluster_id's regional endpoint (see routing.py), or to
            `observatory_org_host` without cluster_id, with an Observatory
            token. An org-wide watch that can't open there (a connection or
            TLS error, HTTP 502, 503 or 504, or `unavailable`) is opened once
            at another region's endpoint; cursors work in every region.
        queries: one PromQL string, a list of them (named "q0", "q1", ...), or
            a {name: query} mapping. Each event carries its query's name.
        cluster_id: watch one cluster; omit to watch the whole organization.
            A blank value is rejected.
        step: evaluation interval: "30s", a Prometheus duration ("5m", "1h30m"),
            HH:MM:SS ("00:05:00"), seconds, or a datetime.timedelta. The server
            defaults to its configured minimum ("15s" by default) and rejects
            shorter or non-whole-second steps with `invalid_argument`.
        mode: "samples" (every new point) or "changes" (series appearing and
            disappearing).
        cursor: resume from this cursor, for example a previous
            `stream.cursor`.
        include_heartbeats: also yield heartbeat events (skipped by default).
        reconnect: resume with current credentials after the maximum lifetime,
            token expiry, a server drain, or a broken connection.
        max_reconnect_attempts: consecutive reconnects that end in an error
            without delivering data (heartbeats don't count) before that error
            is raised. Data, a clean end such as the server's maximum
            lifetime, or messages (heartbeats included) received for at least
            read_timeout after the reconnect resets the count. A quiet stream
            therefore runs indefinitely, even behind a proxy that cuts long
            connections.
        reconnect_backoff: least delay before any reconnect, in seconds, plus
            up to half again of jitter. It doubles with each failed reconnect,
            up to 30s with the jitter, and is never shorter than the server's
            Retry-After.
        read_timeout: seconds with no bytes before the connection is presumed
            dead (raises ConnectError("unavailable")). None waits forever.
        connect_timeout: seconds to connect and send the request.
        headers: extra request headers.
        http: an httpx.Client to send with (for a proxy or custom TLS); its
            base_url must be the Observatory host, and every connection goes
            there. By default one is created from the configuration and closed
            with the stream.

    The connection opens on first iteration, so errors such as
    ConnectError("permission_denied") are raised from the loop.
    """
    config = _configuration(client)
    request = _watch_request(queries, cluster_id, step, mode, cursor)
    options = _Options(include_heartbeats, read_timeout, connect_timeout, headers, reconnect,
                       max_reconnect_attempts, reconnect_backoff, _token_source(config))
    return ServerStream(*_sync_http(config, http, cluster_id), WATCH_PROCEDURE, request, _decode_watch, options)


def tail(
    client: Any,
    query: Optional[str] = None,
    *,
    cluster_id: Optional[str] = None,
    since: Optional[datetime.datetime] = None,
    cursor: str = "",
    include_heartbeats: bool = False,
    reconnect: bool = False,
    max_reconnect_attempts: int = 5,
    reconnect_backoff: float = DEFAULT_RECONNECT_BACKOFF,
    read_timeout: Optional[float] = DEFAULT_READ_TIMEOUT,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    headers: Optional[Mapping[str, str]] = None,
    http: Optional[httpx.Client] = None,
) -> ServerStream[TailEvent]:
    """Open a Tail stream of one cluster's logs. Iterate the result to receive
    TailEvents.

    Args:
        query: LogsQL, sent as written.
        cluster_id: the cluster whose logs to tail.
        since: start from this time (timezone-aware) rather than now.
        cursor: resume at this cursor, for example a previous `stream.cursor`.

    The other arguments are as for `watch`. A resumed tail starts at the
    cursor's timestamp, so lines sharing it may be delivered again; dedupe on
    `_time` + `_stream_id` if that matters. Heartbeats update `stream.cursor`
    even when hidden. Before the first cursor, a tail without `since` reconnects
    from when it first opened. Starts older than one hour are rejected.
    """
    config = _configuration(client)
    request = _tail_request(query, cluster_id, since, cursor)
    options = _Options(include_heartbeats, read_timeout, connect_timeout, headers, reconnect,
                       max_reconnect_attempts, reconnect_backoff, _token_source(config))
    return ServerStream(*_sync_http(config, http, cluster_id), TAIL_PROCEDURE, request, _decode_tail, options)


def awatch(
    client: Any,
    queries: Optional[Queries] = None,
    *,
    cluster_id: Optional[str] = None,
    step: Optional[Duration] = None,
    mode: str = "samples",
    cursor: str = "",
    include_heartbeats: bool = False,
    reconnect: bool = False,
    max_reconnect_attempts: int = 5,
    reconnect_backoff: float = DEFAULT_RECONNECT_BACKOFF,
    read_timeout: Optional[float] = DEFAULT_READ_TIMEOUT,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    headers: Optional[Mapping[str, str]] = None,
    http: Optional[httpx.AsyncClient] = None,
) -> AsyncServerStream[WatchEvent]:
    """Async `watch`, with the same arguments (`http` is an httpx.AsyncClient).
    Use `async with awatch(...) as stream: async for event in stream: ...`."""
    config = _configuration(client)
    request = _watch_request(queries, cluster_id, step, mode, cursor)
    options = _Options(include_heartbeats, read_timeout, connect_timeout, headers, reconnect,
                       max_reconnect_attempts, reconnect_backoff, _token_source(config))
    return AsyncServerStream(*_async_http(config, http, cluster_id), WATCH_PROCEDURE, request, _decode_watch, options)


def atail(
    client: Any,
    query: Optional[str] = None,
    *,
    cluster_id: Optional[str] = None,
    since: Optional[datetime.datetime] = None,
    cursor: str = "",
    include_heartbeats: bool = False,
    reconnect: bool = False,
    max_reconnect_attempts: int = 5,
    reconnect_backoff: float = DEFAULT_RECONNECT_BACKOFF,
    read_timeout: Optional[float] = DEFAULT_READ_TIMEOUT,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    headers: Optional[Mapping[str, str]] = None,
    http: Optional[httpx.AsyncClient] = None,
) -> AsyncServerStream[TailEvent]:
    """Async `tail`, with the same arguments (`http` is an httpx.AsyncClient)."""
    config = _configuration(client)
    request = _tail_request(query, cluster_id, since, cursor)
    options = _Options(include_heartbeats, read_timeout, connect_timeout, headers, reconnect,
                       max_reconnect_attempts, reconnect_backoff, _token_source(config))
    return AsyncServerStream(*_async_http(config, http, cluster_id), TAIL_PROCEDURE, request, _decode_tail, options)


def _watch_request(
    queries: Optional[Queries], cluster_id: Optional[str], step: Optional[Duration],
    mode: str, cursor: str,
) -> Dict[str, Any]:
    if mode not in WATCH_MODES:
        raise ValueError(f"mode must be one of {sorted(WATCH_MODES)}, got {mode!r}")
    request: Dict[str, Any] = {"queries": _watch_queries(queries), "mode": WATCH_MODES[mode]}
    # Only an omitted cluster_id is org-wide; a blank one never widens the stream.
    if cluster_id is not None:
        request["clusterId"] = _nonblank(cluster_id, "cluster_id")
    if step is not None:
        request["step"] = to_duration_seconds(step)
    if cursor:
        request["cursor"] = cursor
    return request


def _tail_request(
    query: Optional[str], cluster_id: Optional[str], since: Optional[datetime.datetime],
    cursor: str,
) -> Dict[str, Any]:
    request: Dict[str, Any] = {"clusterId": _nonblank(cluster_id, "cluster_id"), "query": _nonblank(query, "query")}
    if since is not None:
        request["since"] = rfc3339(since, "since")
    if cursor:
        request["cursor"] = cursor
    return request


@dataclass(frozen=True)
class _Options:
    include_heartbeats: bool
    read_timeout: Optional[float]
    connect_timeout: float
    headers: Optional[Mapping[str, str]]
    reconnect: bool
    max_reconnect_attempts: int
    reconnect_backoff: float
    token: Callable[[], str]

    def alive_after(self) -> float:
        """Seconds an attempt must keep receiving messages to count as healthy
        however it ends."""
        return self.read_timeout if self.read_timeout is not None else DEFAULT_READ_TIMEOUT

    def timeout(self) -> httpx.Timeout:
        # httpx timeouts are per operation, never a total, so a long-lived
        # stream is only cut when no bytes arrive for read_timeout.
        return httpx.Timeout(
            connect=self.connect_timeout,
            read=self.read_timeout,
            write=self.connect_timeout,
            pool=self.connect_timeout,
        )

    def request_headers(self) -> Dict[str, str]:
        out = dict(self.headers or {})
        out.update(
            {
                "Content-Type": "application/connect+json",
                "Connect-Protocol-Version": "1",
                # No Connect-Accept-Encoding, so the server sends uncompressed
                # messages; identity keeps any HTTP-level gzip off the stream.
                "Accept-Encoding": "identity",
                # Fetched per connect, so a reconnect gets a fresh token.
                "Authorization": self.token(),
            }
        )
        return out


class _Stream(Generic[E]):
    """State and protocol handling shared by the sync and async streams."""

    def __init__(self, route: Optional["_Route"], procedure: str, request: Dict[str, Any],
                 decode: Callable[[Dict[str, Any]], E], options: _Options) -> None:
        self._route = route
        self._procedure = procedure
        self._request = request
        self._decode = decode
        self._options = options
        self.cursor: str = str(request.get("cursor") or "")
        """Last non-empty cursor received (or the one the stream started from).
        Pass it as `cursor=` to resume."""
        self.response_headers: Optional[httpx.Headers] = None
        """Headers of the most recent HTTP response."""
        self.trailers: Dict[str, List[str]] = {}
        """Metadata from the most recent end-of-stream message."""
        self.reconnects = 0
        """How many times this stream has reconnected."""
        self._closed = False
        self._opened_at: Optional[str] = None
        self._answered = False
        self._last_message: Optional[float] = None

    def _body(self) -> bytes:
        request = dict(self._request)
        if self.cursor:
            request["cursor"] = self.cursor
        elif self._procedure == TAIL_PROCEDURE and "since" not in request:
            # Until a line or heartbeat supplies a cursor, preserve the original start.
            if self._opened_at is None:
                self._opened_at = rfc3339(datetime.datetime.now(datetime.timezone.utc))
            else:
                request["since"] = self._opened_at
        return _envelope(json.dumps(request).encode())

    def _check_head(self, response: httpx.Response) -> None:
        self.response_headers = response.headers
        self._answered = True
        content_type = response.headers.get("content-type", "")
        if response.status_code == 200 and content_type.startswith("application/connect+json"):
            return
        if response.status_code == 200:
            raise ConnectError(
                "unknown",
                f"unexpected content-type {content_type!r}; is observatory_host the Observatory API root?",
                http_status=200,
            )
        raise _http_error(response)

    def _messages(self, parser: _EnvelopeParser, chunk: bytes) -> Iterator[E]:
        """Decode the complete messages in chunk; raise on end-of-stream errors."""
        for flags, payload in parser.feed(chunk):
            self._last_message = _clock()
            if flags & _FLAG_COMPRESSED:
                raise ConnectError("internal", "server sent a compressed message, but this client does not accept compression")
            if flags & _FLAG_END_STREAM:
                parser.ended = True
                self._end_stream(payload)
                return
            event = self._decode(_json(payload))
            if event.cursor:
                self.cursor = event.cursor
            yield event

    def _end_stream(self, payload: bytes) -> None:
        end = _json(payload) if payload else {}
        self.trailers = {k: list(v) for k, v in (end.get("metadata") or {}).items()}
        err = end.get("error")
        if err:
            raise ConnectError(
                str(err.get("code") or "unknown"),
                str(err.get("message") or ""),
                details=err.get("details"),
                metadata=self.trailers,
            )

    def _visible(self, event: E) -> bool:
        return self._options.include_heartbeats or not event.is_heartbeat

    def _healthy(self, delivered: bool, started: float) -> bool:
        """Whether an attempt opened at started proved the stream works: it
        yielded data, or kept receiving messages for at least read_timeout.
        A connection that only stays open without sending doesn't count, so a
        hung server still runs out of reconnects."""
        last = self._last_message
        return delivered or (last is not None and last - started >= self._options.alive_after())

    def _url(self, host: Optional[str]) -> str:
        return host + self._procedure if host else self._procedure

    def _retry_host(self, err: Optional[ConnectError], received: bool, retried: bool, host: Optional[str]) -> Optional[str]:
        """Where to open again at once after a connection that delivered
        nothing failed, or None: once per open, see _Route.retry_host."""
        if err is None or received or retried or self._closed or self._route is None or host is None:
            return None
        return self._route.retry_host(err, host, self.response_headers if self._answered else None)

    def _after_attempt(
        self, healthy: bool, failures: int, err: Optional[ConnectError]
    ) -> Tuple[int, Optional[float]]:
        """Decide what follows one attempt; returns (failures, delay) or raises.
        healthy is _healthy's verdict on the attempt; failures counts
        consecutive reconnects that ended in an error without being healthy.
        A delay of None means stop iterating cleanly."""
        opts = self._options
        if self._closed:
            # Closed while reading: the error is the interrupted read.
            return failures, None
        if not opts.reconnect:
            if err is not None:
                raise err
            return failures, None
        if err is not None and err.code not in RECONNECT_CODES and not _is_token_expired(err):
            raise err
        if err is None or healthy:
            # A clean end such as the server's maximum lifetime, data, or a
            # connection that held for read_timeout before something cut it:
            # the stream works, however quiet.
            failures = 0
        else:
            # The first attempt isn't a reconnect, so its failure isn't counted.
            if self.reconnects:
                failures += 1
            if failures >= opts.max_reconnect_attempts:
                raise err
        return failures, self._reconnect_delay(failures, err)

    def _reconnect_delay(self, failures: int, err: Optional[ConnectError]) -> float:
        backoff = self._options.reconnect_backoff
        doubled = backoff * 2 ** min(failures, 16)
        delay = min(max(MAX_RECONNECT_BACKOFF, backoff), doubled * (1 + random.random() / 2))
        if err is not None and err.retry_after is not None:
            delay = max(delay, err.retry_after)
        return delay


class ServerStream(_Stream[E]):
    """A server stream; iterate it for events. Use it as a context manager so
    leaving the loop early closes the HTTP connection.

    close() may be called from another thread to stop a loop blocked waiting
    for the next event: the loop then ends cleanly, without an error."""

    def __init__(self, http: httpx.Client, owns_http: bool, route: Optional["_Route"], procedure: str,
                 request: Dict[str, Any], decode: Callable[[Dict[str, Any]], E], options: _Options) -> None:
        super().__init__(route, procedure, request, decode, options)
        self._http = http
        self._owns_http = owns_http
        self._response: Optional[httpx.Response] = None
        self._events: Optional[Generator[E, None, None]] = None
        # Held while the iterating thread is inside the event generator, which
        # another thread must not close.
        self._iterating = threading.Lock()
        self._wake = threading.Event()

    def __enter__(self) -> "ServerStream[E]":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __iter__(self) -> "ServerStream[E]":
        return self

    def __next__(self) -> E:
        with self._iterating:
            if self._events is None:
                if self._closed:
                    raise StopIteration
                self._events = self._run()
            try:
                return next(self._events)
            except StopIteration:
                if self._closed:
                    self._release()
                raise

    def close(self) -> None:
        """Close the HTTP stream. Safe to call more than once, and from another
        thread while a loop is waiting for events: that loop then ends."""
        self._closed = True
        self._wake.set()
        if not self._iterating.acquire(blocking=False):
            # Another thread is iterating: unblock its read, and it releases
            # the stream when its loop ends.
            self._interrupt()
            return
        try:
            self._release()
        finally:
            self._iterating.release()

    def _release(self) -> None:
        if self._events is not None:
            self._events.close()
        if self._response is not None:
            self._response.close()
            self._response = None
        if self._owns_http:
            self._http.close()

    def _interrupt(self) -> None:
        """End a read blocked in another thread. Shutting the socket down wakes
        the read without touching httpx state that thread is using; a transport
        without a socket has its response closed instead."""
        response = self._response
        if response is None:
            return
        network_stream = response.extensions.get("network_stream")
        sock = network_stream.get_extra_info("socket") if network_stream is not None else None
        if isinstance(sock, socket.socket):
            try:
                # socket.socket's own shutdown, also for an SSLSocket, whose
                # override would drop its TLS state under the reading thread.
                socket.socket.shutdown(sock, socket.SHUT_RDWR)
                if sys.platform == "win32":
                    # There a shutdown does not wake a read that is already
                    # waiting; closing the handle does.
                    socket.close(sock.detach())
                return
            except OSError:
                pass
        response.close()

    def _run(self) -> Generator[E, None, None]:
        failures = 0
        retry_host: Optional[str] = None
        while not self._closed:
            received = delivered = False
            err: Optional[ConnectError] = None
            host = retry_host or (self._route.host() if self._route is not None else None)
            retried, retry_host = retry_host is not None, None
            started, self._last_message, self._answered = _clock(), None, False
            try:
                for event in self._attempt(host):
                    received = True
                    delivered = delivered or event.kind in _DATA_KINDS
                    if self._closed:
                        return
                    if self._visible(event):
                        yield event
            except ConnectError as e:
                err = e
            retry_host = self._retry_host(err, received, retried, host)
            if retry_host is not None:
                continue
            failures, delay = self._after_attempt(self._healthy(delivered, started), failures, err)
            if delay is None:
                return
            if self._wake.wait(delay):
                return
            self.reconnects += 1

    def _attempt(self, host: Optional[str]) -> Iterator[E]:
        request = self._http.build_request(
            "POST", self._url(host), content=self._body(),
            headers=self._options.request_headers(), timeout=self._options.timeout(),
        )
        try:
            response = self._http.send(request, stream=True)
        except httpx.TransportError as e:
            raise _transport_error(e, self._options) from e
        self._response = response
        # close() in another thread may have looked for a response to
        # interrupt before this one was set.
        if self._closed:
            response.close()
            self._response = None
            return
        try:
            if response.status_code != 200:
                response.read()
            self._check_head(response)
            parser = _EnvelopeParser()
            for chunk in response.iter_bytes():
                yield from self._messages(parser, chunk)
                if parser.ended:
                    return
            parser.finish()
        except httpx.TransportError as e:
            raise _transport_error(e, self._options) from e
        finally:
            response.close()
            self._response = None


class AsyncServerStream(_Stream[E]):
    """Async server stream; use `async with` and `async for`."""

    def __init__(self, http: httpx.AsyncClient, owns_http: bool, route: Optional["_Route"], procedure: str,
                 request: Dict[str, Any], decode: Callable[[Dict[str, Any]], E], options: _Options) -> None:
        super().__init__(route, procedure, request, decode, options)
        self._http = http
        self._owns_http = owns_http
        self._response: Optional[httpx.Response] = None
        self._events: Optional[AsyncGenerator[E, None]] = None

    async def __aenter__(self) -> "AsyncServerStream[E]":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    def __aiter__(self) -> "AsyncServerStream[E]":
        return self

    async def __anext__(self) -> E:
        if self._events is None:
            if self._closed:
                raise StopAsyncIteration
            self._events = self._run()
        return await self._events.__anext__()

    async def aclose(self) -> None:
        """Close the HTTP stream. Safe to call more than once."""
        self._closed = True
        if self._events is not None:
            await self._events.aclose()
        if self._response is not None:
            await self._response.aclose()
            self._response = None
        if self._owns_http:
            await self._http.aclose()

    async def _run(self) -> AsyncGenerator[E, None]:
        failures = 0
        retry_host: Optional[str] = None
        while True:
            received = delivered = False
            err: Optional[ConnectError] = None
            host = retry_host
            if host is None and self._route is not None:
                # Placing a cluster may ask every region for its clusters.
                host = await asyncio.get_running_loop().run_in_executor(None, self._route.host)
            retried, retry_host = retry_host is not None, None
            started, self._last_message, self._answered = _clock(), None, False
            try:
                async for event in self._attempt(host):
                    received = True
                    delivered = delivered or event.kind in _DATA_KINDS
                    if self._visible(event):
                        yield event
            except ConnectError as e:
                err = e
            retry_host = self._retry_host(err, received, retried, host)
            if retry_host is not None:
                continue
            failures, delay = self._after_attempt(self._healthy(delivered, started), failures, err)
            if delay is None:
                return
            await asyncio.sleep(delay)
            self.reconnects += 1

    async def _attempt(self, host: Optional[str]) -> AsyncIterator[E]:
        request = self._http.build_request(
            "POST", self._url(host), content=self._body(),
            headers=self._options.request_headers(), timeout=self._options.timeout(),
        )
        try:
            response = await self._http.send(request, stream=True)
        except httpx.TransportError as e:
            raise _transport_error(e, self._options) from e
        self._response = response
        try:
            if response.status_code != 200:
                await response.aread()
            self._check_head(response)
            parser = _EnvelopeParser()
            async for chunk in response.aiter_bytes():
                for event in self._messages(parser, chunk):
                    yield event
                if parser.ended:
                    return
            parser.finish()
        except httpx.TransportError as e:
            raise _transport_error(e, self._options) from e
        finally:
            await response.aclose()
            self._response = None


class _EnvelopeParser:
    """Splits a byte stream into Connect envelopes (flags, payload)."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self.ended = False

    def feed(self, chunk: bytes) -> Iterator[Tuple[int, bytes]]:
        self._buf.extend(chunk)
        while len(self._buf) >= _ENVELOPE.size:
            flags, length = _ENVELOPE.unpack_from(self._buf)
            if length > MAX_MESSAGE_BYTES:
                raise ConnectError("resource_exhausted", f"stream message of {length} bytes exceeds the {MAX_MESSAGE_BYTES}-byte limit")
            end = _ENVELOPE.size + length
            if len(self._buf) < end:
                return
            payload = bytes(self._buf[_ENVELOPE.size:end])
            del self._buf[:end]
            yield flags, payload

    def finish(self) -> None:
        """Raise for a body that ended without an end-of-stream message."""
        if not self.ended:
            raise ConnectError("unavailable", "stream ended without an end-of-stream message")


def _configuration(client: Any) -> Any:
    from vpcloud_client.api_client import ApiClient
    from vpcloud_client.configuration import Configuration

    if isinstance(client, ApiClient):
        return client.configuration
    if isinstance(client, Configuration):
        return client
    raise TypeError(f"expected a vpcloud_client ApiClient or Configuration, got {type(client).__name__}")


def _token_source(config: Any) -> Callable[[], str]:
    """The Authorization value for Observatory, resolved per connect. Raises
    AuthenticationError without Observatory credentials: the Harbor token is
    never sent to observatory_host."""
    def token() -> str:
        return config.auth_settings(service="observatory")["bearerAuth"]["value"]
    return token


def _verify(config: Any) -> Any:
    if not config.verify_ssl:
        return False
    return config.ssl_ca_cert or True


class _Route:
    """Where each connection of a stream goes, decided as it opens: the
    cluster's regional endpoint, or observatory_org_host for an org-wide watch
    (see routing.py)."""

    def __init__(self, config: Any, cluster_id: Optional[str]) -> None:
        self._config = config
        self._cluster_id = cluster_id

    def host(self) -> str:
        from vpcloud_client import routing

        if self._cluster_id:
            return routing.cluster_host(self._config, self._cluster_id)
        return routing.org_host(self._config)[0]

    def retry_host(self, err: ConnectError, host: str, headers: Optional[Mapping[str, str]]) -> Optional[str]:
        """Where to open again at once after a connection to host delivered
        nothing: for a cluster, the endpoint a misdirected error names; for an
        org-wide watch on https://observatory.voltagepark.com, another region's
        endpoint after a connection or TLS error, HTTP 502, 503 or 504, or
        `unavailable` other than a read timeout. None otherwise. headers is the
        attempt's response headers, if it got a response."""
        from vpcloud_client import routing

        if self._cluster_id:
            if not self._config._observatory_routes_clusters():
                return None
            hint = routing.misdirect_hint({"details": err.details}, routing.merged_headers(err.metadata, headers))
            if hint is None:
                return None
            endpoint = routing.place(self._config, self._cluster_id, hint)
            return None if endpoint is None or routing.same_host(endpoint, host) else endpoint
        if isinstance(err.__cause__, httpx.ReadTimeout):
            return None
        if not routing.is_org_endpoint(host) or not routing.fails_over(err.http_status, err.code):
            return None
        return routing.failover_host(routing.answering_realm(routing.merged_headers(err.metadata, headers)), watch=True)


def _sync_http(config: Any, http: Optional[httpx.Client], cluster_id: Optional[str]) -> Tuple[httpx.Client, bool, Optional[_Route]]:
    if http is not None:
        _require_base_url(http)
        return http, False, None
    return httpx.Client(verify=_verify(config)), True, _Route(config, cluster_id)


def _async_http(config: Any, http: Optional[httpx.AsyncClient], cluster_id: Optional[str]) -> Tuple[httpx.AsyncClient, bool, Optional[_Route]]:
    if http is not None:
        _require_base_url(http)
        return http, False, None
    return httpx.AsyncClient(verify=_verify(config)), True, _Route(config, cluster_id)


def _require_base_url(http: Any) -> None:
    if not http.base_url.host:
        raise ValueError("the httpx client needs base_url set to the Observatory host, e.g. https://observatory.voltagepark.com")


def _watch_queries(queries: Optional[Queries]) -> List[Dict[str, str]]:
    if queries is None:
        raise ValueError("queries must contain at least one query")
    if isinstance(queries, str):
        return [{"name": "q0", "query": _nonblank(queries, "query")}]
    if isinstance(queries, Mapping):
        pairs = list(queries.items())
    elif isinstance(queries, Iterable) and not isinstance(queries, (bytes, bytearray)):
        pairs = [(f"q{i}", q) for i, q in enumerate(queries)]
    else:
        raise ValueError("queries must be a nonblank query string, sequence, or mapping")
    if not pairs:
        raise ValueError("queries must contain at least one query")
    return [{"name": str(name), "query": _nonblank(query, "query")} for name, query in pairs]


def _envelope(payload: bytes) -> bytes:
    return _ENVELOPE.pack(0, len(payload)) + payload


def _json(payload: bytes) -> Dict[str, Any]:
    try:
        value = json.loads(payload)
    except ValueError as e:
        raise ConnectError("internal", f"invalid JSON in stream message: {e}") from e
    if not isinstance(value, dict):
        raise ConnectError("internal", "stream message is not a JSON object")
    return value


def _http_error(response: httpx.Response) -> ConnectError:
    status = response.status_code
    retry_after = _retry_after(response.headers.get("retry-after"))
    body: Any = None
    try:
        body = response.json()
    except ValueError:
        pass
    if isinstance(body, dict) and body.get("code"):
        return ConnectError(
            str(body["code"]),
            str(body.get("message") or ""),
            details=body.get("details"),
            http_status=status,
            retry_after=retry_after,
        )
    text = response.text.strip()[:300]
    return ConnectError(_HTTP_STATUS_CODES.get(status, "unknown"), text or f"HTTP {status}",
                        http_status=status, retry_after=retry_after)


def _retry_after(value: Optional[str]) -> Optional[float]:
    """Seconds from a Retry-After header: delay-seconds or an HTTP-date."""
    if not value or not value.strip():
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = email.utils.parsedate_to_datetime(value)
        except (TypeError, ValueError, IndexError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=datetime.timezone.utc)
        seconds = (when - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
    return max(0.0, seconds) if math.isfinite(seconds) else None


def _transport_error(err: httpx.TransportError, options: _Options) -> ConnectError:
    if isinstance(err, httpx.ReadTimeout):
        return ConnectError(
            "unavailable",
            f"no data from the server for {options.read_timeout}s (heartbeats are about every 15s); connection presumed dead",
        )
    return ConnectError("unavailable", f"httpx.{type(err).__name__}: {err}")


def _field(message: Mapping[str, Any], camel: str, snake: str) -> Any:
    return message[camel] if camel in message else message.get(snake)


def _bytes_json(value: Any) -> Any:
    return None if value is None else _decode_json_bytes(value, lenient=True)


_FRACTION = re.compile(r"\.(\d{6})\d+")


def _timestamp(value: Any) -> Optional[datetime.datetime]:
    if not value:
        return None
    # Timestamps carry up to nanoseconds; datetime holds microseconds.
    text = _FRACTION.sub(r".\1", str(value)).replace("Z", "+00:00")
    return datetime.datetime.fromisoformat(text)


def _decode_watch(message: Dict[str, Any]) -> WatchEvent:
    cursor = str(message.get("cursor") or "")
    if "heartbeat" in message:
        return WatchEvent(kind="heartbeat", cursor=cursor, raw=message)
    samples = message.get("samples")
    if samples is not None:
        result = samples.get("result") or {}
        return WatchEvent(
            kind="samples",
            cursor=cursor,
            name=str(samples.get("name") or ""),
            result_type=str(_field(result, "resultType", "result_type") or ""),
            result=_bytes_json(_field(result, "resultJson", "result_json")),
            raw=message,
        )
    change = message.get("change")
    if change is not None:
        return WatchEvent(
            kind="change",
            cursor=cursor,
            name=str(change.get("name") or ""),
            time=_timestamp(change.get("time")),
            appeared=[_bytes_json(v) for v in _field(change, "appearedJson", "appeared_json") or []],
            disappeared=[_bytes_json(v) for v in _field(change, "disappearedJson", "disappeared_json") or []],
            raw=message,
        )
    return WatchEvent(kind="unknown", cursor=cursor, raw=message)


def _decode_tail(message: Dict[str, Any]) -> TailEvent:
    cursor = str(message.get("cursor") or "")
    if "heartbeat" in message:
        return TailEvent(kind="heartbeat", cursor=cursor, raw=message)
    line = _field(message, "lineJson", "line_json")
    if line is not None:
        return TailEvent(kind="line", cursor=cursor, line=_bytes_json(line), raw=message)
    return TailEvent(kind="unknown", cursor=cursor, raw=message)
