"""Route data source status and conservative Namma BMTC static API adapter."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import time
from dataclasses import asdict
from typing import Any, Callable
from urllib.error import URLError
from urllib.request import Request, urlopen


BASE_URL = "https://bmtcmobileapi.karnataka.gov.in/WebAPI"
SOURCE_REFERENCE = "https://github.com/PratyushBalaji/BMTC-API"
DEFAULT_TIMEOUT_SECONDS = 5.0
DEFAULT_CACHE_TTL_SECONDS = 24 * 60 * 60


class ProviderError(RuntimeError):
    """Raised when the configured upstream is unavailable or malformed."""


@dataclass(frozen=True)
class RouteRecord:
    route_id: int
    route_number: str
    route_name: str
    from_stop_id: int | None
    from_stop: str
    to_stop_id: int | None
    to_stop: str


def parse_route_catalog(payload: Any) -> list[RouteRecord]:
    """Parse the documented GetAllRouteList envelope without guessing fields."""
    if not isinstance(payload, dict) or payload.get("Issuccess") is not True:
        raise ProviderError("Namma BMTC route catalog did not report success.")
    data = payload.get("data")
    if not isinstance(data, list):
        raise ProviderError("Namma BMTC route catalog has no data array.")
    records: list[RouteRecord] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        try:
            route_id = int(item["routeid"])
            route_number = str(item["routeno"]).strip()
            route_name = str(item.get("routename") or "").strip()
            from_stop = str(item.get("fromstation") or "").strip()
            to_stop = str(item.get("tostation") or "").strip()
            from_stop_id = int(item["fromstationid"]) if item.get("fromstationid") not in (None, "") else None
            to_stop_id = int(item["tostationid"]) if item.get("tostationid") not in (None, "") else None
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderError("Namma BMTC route catalog contains an invalid route entry.") from exc
        if not route_number:
            raise ProviderError("Namma BMTC route catalog contains a route without a number.")
        records.append(RouteRecord(route_id, route_number, route_name, from_stop_id, from_stop, to_stop_id, to_stop))
    if not records:
        raise ProviderError("Namma BMTC route catalog was empty.")
    return records


def parse_ordered_stops(payload: Any) -> list[dict[str, Any]]:
    """Parse the documented route detail response, preserving source order."""
    if not isinstance(payload, dict) or payload.get("Issuccess") is not True:
        raise ProviderError("Namma BMTC route detail did not report success.")
    data = payload.get("data")
    if not isinstance(data, list):
        raise ProviderError("Namma BMTC route detail has no data array.")
    stops: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        name = item.get("stationname") or item.get("station_name") or item.get("stopname")
        stop_id = item.get("stationid") or item.get("station_id") or item.get("stopid")
        if not isinstance(name, str) or not name.strip():
            raise ProviderError("Namma BMTC route detail contains an unknown stop shape.")
        stops.append({"stop_id": str(stop_id) if stop_id is not None else None, "stop_name": name.strip()})
    if not stops:
        raise ProviderError("Namma BMTC route detail was empty.")
    return stops


class NammaBmtcProvider:
    """Opt-in static route provider with persistent catalog caching and strict limits."""

    def __init__(
        self,
        *,
        enabled: bool | None = None,
        cache_path: Path | None = None,
        ttl_seconds: int | None = None,
        timeout_seconds: float | None = None,
        post_json: Callable[[str, dict[str, Any], float], Any] | None = None,
    ) -> None:
        self.enabled = enabled if enabled is not None else os.getenv("BMTC_NAMMA_API_ENABLED", "false").lower() == "true"
        root = Path(__file__).resolve().parent.parent
        self.cache_path = cache_path or Path(os.getenv("BMTC_NAMMA_CACHE_PATH", str(root / "data" / "cache" / "namma_routes.json")))
        self.ttl_seconds = ttl_seconds if ttl_seconds is not None else int(os.getenv("BMTC_NAMMA_CACHE_TTL_SECONDS", DEFAULT_CACHE_TTL_SECONDS))
        self.timeout_seconds = timeout_seconds if timeout_seconds is not None else float(os.getenv("BMTC_NAMMA_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS))
        self._post_json = post_json or self._http_post_json
        self._lock = threading.Lock()
        self._last_error: str | None = None

    @staticmethod
    def _http_post_json(url: str, body: dict[str, Any], timeout: float) -> Any:
        request = Request(url, data=json.dumps(body).encode("utf-8"), headers={"Accept": "application/json", "Content-Type": "application/json"}, method="POST")
        try:
            with urlopen(request, timeout=timeout) as response:
                if response.status != 200:
                    raise ProviderError(f"Namma BMTC returned HTTP {response.status}.")
                return json.loads(response.read().decode("utf-8"))
        except URLError as exc:
            raise ProviderError(f"Namma BMTC request failed: {exc.reason}") from exc
        except (TimeoutError, json.JSONDecodeError) as exc:
            raise ProviderError("Namma BMTC request timed out or returned invalid JSON.") from exc

    def _read_cache(self) -> tuple[list[RouteRecord], str] | None:
        try:
            raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
            fetched_at = str(raw["fetched_at"])
            fetched_epoch = float(raw["fetched_epoch"])
            records = [RouteRecord(**row) for row in raw["routes"]]
            if time.time() - fetched_epoch <= self.ttl_seconds and records:
                return records, fetched_at
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            return None
        return None

    def get_catalog(self, *, refresh: bool = False) -> tuple[list[RouteRecord], str]:
        if not self.enabled:
            raise ProviderError("Namma BMTC provider is disabled.")
        with self._lock:
            if not refresh:
                cached = self._read_cache()
                if cached:
                    return cached
            try:
                payload = self._post_json(f"{BASE_URL}/GetAllRouteList", {}, self.timeout_seconds)
                records = parse_route_catalog(payload)
                fetched_at = datetime.now(timezone.utc).isoformat()
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.cache_path.with_suffix(self.cache_path.suffix + ".tmp")
                temporary.write_text(json.dumps({"fetched_at": fetched_at, "fetched_epoch": time.time(), "routes": [asdict(r) for r in records]}, ensure_ascii=False), encoding="utf-8")
                temporary.replace(self.cache_path)
                self._last_error = None
                return records, fetched_at
            except Exception as exc:
                self._last_error = str(exc)
                stale = self._read_cache_unchecked()
                if stale:
                    return stale
                raise ProviderError(self._last_error) from exc

    def _read_cache_unchecked(self) -> tuple[list[RouteRecord], str] | None:
        """Return last-known cache even when expired, for outage fallback only."""
        try:
            raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
            records = [RouteRecord(**row) for row in raw["routes"]]
            return (records, str(raw["fetched_at"])) if records else None
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            return None

    def status(self) -> dict[str, Any]:
        cached = self._read_cache()
        return {
            "provider": "namma_bmtc_unofficial_api",
            "enabled": self.enabled,
            "available": bool(cached),
            "fetched_at": cached[1] if cached else None,
            "cache_ttl_seconds": self.ttl_seconds,
            "reference": SOURCE_REFERENCE,
            "fallback": "local_gtfs_sqlite",
            "last_error": self._last_error,
        }


provider = NammaBmtcProvider()
