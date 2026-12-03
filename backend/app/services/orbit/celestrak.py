"""CelesTrak GP (general perturbations) client.

CelesTrak updates element sets roughly every two hours and blocks clients that download
the same data too often. This client therefore:

* caches every response (including "no results") for `min_interval_s` (default 2 h),
* backs off for `backoff_s` (default 1 h) after an HTTP 403/429, refusing to call again,
* sends one request per query and never retries in a loop.

Queries use `NAME=` (substring search) or `CATNR=` (catalogue number), FORMAT=TLE.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal

import httpx

from app import __version__
from app.core.cache import Cache
from app.services.orbit.tle import ParsedTle, TleError, parse_tle_text

logger = logging.getLogger(__name__)

QueryKind = Literal["NAME", "CATNR"]
USER_AGENT = f"ntn-iot-planner/{__version__} (open-source; respects CelesTrak update interval)"
_BACKOFF_KEY = "celestrak:backoff"
_NO_DATA = "No GP data found"


class CelesTrakError(RuntimeError):
    """CelesTrak could not be reached or returned something unusable."""


class CelesTrakRateLimitedError(CelesTrakError):
    """CelesTrak refused us recently; we are backing off and did not send a request."""


@dataclass(frozen=True)
class FetchResult:
    records: list[ParsedTle]
    from_cache: bool


class CelesTrakClient:
    def __init__(
        self,
        cache: Cache,
        base_url: str,
        *,
        http: httpx.AsyncClient | None = None,
        min_interval_s: int = 2 * 3600,
        backoff_s: int = 3600,
        timeout_s: float = 20.0,
    ) -> None:
        self._cache = cache
        self._base_url = base_url
        self._http = http
        self._min_interval_s = min_interval_s
        self._backoff_s = backoff_s
        self._timeout_s = timeout_s

    async def search_by_name(self, name: str) -> FetchResult:
        name = name.strip()
        if len(name) < 3:
            raise ValueError("name search needs at least 3 characters")
        return await self._query("NAME", name.upper())

    async def fetch_by_catnr(self, norad_id: int) -> ParsedTle | None:
        result = await self._query("CATNR", str(int(norad_id)))
        matches = [r for r in result.records if r.norad_id == norad_id]
        return matches[0] if matches else None

    async def _query(self, kind: QueryKind, value: str) -> FetchResult:
        cache_key = f"celestrak:{kind}:{value}"
        cached = await self._cache.get(cache_key)
        if cached is not None:
            return FetchResult(records=self._parse(cached, value), from_cache=True)

        if await self._cache.get(_BACKOFF_KEY) is not None:
            raise CelesTrakRateLimitedError("CelesTrak refused recent requests; backing off")

        text = await self._get(kind, value)
        records = self._parse(text, value)
        await self._cache.set(cache_key, text, self._min_interval_s)
        if kind == "NAME":
            # The same element sets are what a CATNR query would return: cache them under
            # those keys too, so importing then refreshing costs no extra requests.
            for r in records:
                await self._cache.set(
                    f"celestrak:CATNR:{r.norad_id}",
                    f"{r.name}\n{r.line1}\n{r.line2}\n",
                    self._min_interval_s,
                )
        return FetchResult(records=records, from_cache=False)

    async def _get(self, kind: QueryKind, value: str) -> str:
        params = {kind: value, "FORMAT": "TLE"}
        headers = {"User-Agent": USER_AGENT, "Accept": "text/plain"}
        try:
            if self._http is not None:
                resp = await self._http.get(self._base_url, params=params, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=self._timeout_s) as http:
                    resp = await http.get(self._base_url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise CelesTrakError(f"CelesTrak request failed: {type(exc).__name__}") from exc

        logger.info("CelesTrak %s=%s -> HTTP %s", kind, value, resp.status_code)
        if resp.status_code in (403, 429):
            await self._cache.set(_BACKOFF_KEY, "1", self._backoff_s)
            raise CelesTrakRateLimitedError(
                f"CelesTrak returned HTTP {resp.status_code}; backing off"
            )
        # "No match" is a 404 with this body: a valid, cacheable empty answer.
        if resp.status_code == 404 and _NO_DATA in resp.text:
            return ""
        if resp.status_code != 200:
            raise CelesTrakError(f"CelesTrak returned HTTP {resp.status_code}")
        return resp.text

    @staticmethod
    def _parse(text: str, value: str) -> list[ParsedTle]:
        if not text.strip() or _NO_DATA in text:
            return []
        try:
            return parse_tle_text(text)
        except TleError as exc:
            raise CelesTrakError(f"unparseable CelesTrak response for {value!r}: {exc}") from exc
