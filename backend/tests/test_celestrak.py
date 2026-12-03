from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from app.core.cache import MemoryCache
from app.services.orbit.celestrak import (
    CelesTrakClient,
    CelesTrakError,
    CelesTrakRateLimitedError,
)

FIXTURES = Path(__file__).parent / "fixtures"
BASE = "https://celestrak.test/NORAD/elements/gp.php"


class Recorder:
    def __init__(self, handler: Callable[[httpx.Request], httpx.Response]) -> None:
        self.requests: list[httpx.Request] = []
        self._handler = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._handler(request)


def make_client(
    handler: Callable[[httpx.Request], httpx.Response],
) -> tuple[CelesTrakClient, Recorder, MemoryCache]:
    rec = Recorder(handler)
    cache = MemoryCache()
    http = httpx.AsyncClient(transport=httpx.MockTransport(rec))
    return CelesTrakClient(cache, BASE, http=http), rec, cache


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_bytes().decode()


async def test_search_sends_expected_query_and_caches() -> None:
    client, rec, _ = make_client(
        lambda r: httpx.Response(200, text=fixture_text("celestrak_name_sateliot.tle"))
    )
    first = await client.search_by_name("sateliot")
    second = await client.search_by_name("SATELIOT")
    assert len(first.records) == 4 and not first.from_cache
    assert second.from_cache and len(second.records) == 4
    assert len(rec.requests) == 1  # never re-requests the same data within the interval
    req = rec.requests[0]
    assert req.url.params["NAME"] == "SATELIOT"
    assert req.url.params["FORMAT"] == "TLE"
    assert req.headers["User-Agent"].startswith("ntn-iot-planner/")


async def test_name_search_fills_catnr_cache() -> None:
    client, rec, _ = make_client(
        lambda r: httpx.Response(200, text=fixture_text("celestrak_name_sateliot.tle"))
    )
    found = await client.search_by_name("SATELIOT")
    for r in found.records:
        tle = await client.fetch_by_catnr(r.norad_id)
        assert tle is not None and tle.line1 == r.line1 and tle.name == r.name
    assert len(rec.requests) == 1  # the per-satellite lookups were served from cache


async def test_no_match_404_is_empty_and_cached() -> None:
    client, rec, _ = make_client(lambda r: httpx.Response(404, text="No GP data found"))
    assert (await client.search_by_name("NOSUCHSAT")).records == []
    assert (await client.search_by_name("NOSUCHSAT")).records == []
    assert len(rec.requests) == 1


async def test_fetch_by_catnr_returns_matching_record() -> None:
    client, rec, _ = make_client(
        lambda r: httpx.Response(200, text=fixture_text("celestrak_catnr_25544.tle"))
    )
    tle = await client.fetch_by_catnr(25544)
    assert tle is not None and tle.name == "ISS (ZARYA)"
    assert rec.requests[0].url.params["CATNR"] == "25544"


async def test_fetch_by_catnr_not_found() -> None:
    client, _, _ = make_client(lambda r: httpx.Response(404, text="No GP data found"))
    assert await client.fetch_by_catnr(99999) is None


@pytest.mark.parametrize("code", [403, 429])
async def test_refusal_triggers_backoff_without_further_requests(code: int) -> None:
    client, rec, _ = make_client(lambda r: httpx.Response(code, text="Forbidden"))
    with pytest.raises(CelesTrakRateLimitedError):
        await client.search_by_name("SATELIOT")
    with pytest.raises(CelesTrakRateLimitedError):
        await client.fetch_by_catnr(25544)  # a different query is blocked too
    assert len(rec.requests) == 1


async def test_server_error_is_not_cached() -> None:
    client, rec, _ = make_client(lambda r: httpx.Response(500, text="oops"))
    for _ in range(2):
        with pytest.raises(CelesTrakError, match="HTTP 500"):
            await client.search_by_name("SATELIOT")
    assert len(rec.requests) == 2


async def test_unparseable_body_raises() -> None:
    client, _, _ = make_client(lambda r: httpx.Response(200, text="<html>maintenance</html>"))
    with pytest.raises(CelesTrakError, match="unparseable"):
        await client.search_by_name("SATELIOT")


async def test_network_error_wrapped() -> None:
    def boom(r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    client, _, _ = make_client(boom)
    with pytest.raises(CelesTrakError, match="ConnectError"):
        await client.search_by_name("SATELIOT")


async def test_short_search_rejected_before_any_request() -> None:
    client, rec, _ = make_client(lambda r: httpx.Response(200, text=""))
    with pytest.raises(ValueError, match="3 characters"):
        await client.search_by_name("ab")
    assert rec.requests == []
