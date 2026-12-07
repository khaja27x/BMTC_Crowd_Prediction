"""Saved-response tests for route source parsing, caching, fallback, and direction."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.route_sources import NammaBmtcProvider, ProviderError, parse_ordered_stops, parse_route_catalog


CATALOG = {
    "Issuccess": True,
    "data": [
        {"routeid": 8123, "routeno": "500-DJ UP", "routename": "A-B", "fromstationid": 11,
         "fromstation": "Tin Factory", "tostationid": 22, "tostation": "Hennur Cross"},
        {"routeid": 8124, "routeno": "500-DJ DOWN", "routename": "B-A", "fromstationid": 22,
         "fromstation": "Hennur Cross", "tostationid": 11, "tostation": "Tin Factory"},
    ],
}


class RouteSourceTests(unittest.TestCase):
    def test_catalog_keeps_direction_specific_route_ids_and_names(self):
        routes = parse_route_catalog(CATALOG)
        self.assertEqual([route.route_id for route in routes], [8123, 8124])
        self.assertEqual([route.route_number for route in routes], ["500-DJ UP", "500-DJ DOWN"])

    def test_ordered_stop_parser_preserves_source_order(self):
        stops = parse_ordered_stops({"Issuccess": True, "data": [
            {"stationname": "Tin Factory", "stationid": 11},
            {"stationname": "Hennur Cross", "stationid": 22},
        ]})
        self.assertEqual([stop["stop_name"] for stop in stops], ["Tin Factory", "Hennur Cross"])

    def test_rejects_unknown_or_unsuccessful_payload(self):
        with self.assertRaises(ProviderError):
            parse_route_catalog({"Issuccess": False, "data": []})
        with self.assertRaises(ProviderError):
            parse_ordered_stops({"Issuccess": True, "data": [{"mystery": "x"}]})

    def test_cache_hit_avoids_second_upstream_request(self):
        with tempfile.TemporaryDirectory() as folder:
            calls = []
            provider = NammaBmtcProvider(enabled=True, cache_path=Path(folder) / "routes.json",
                post_json=lambda *args: calls.append(args) or CATALOG)
            first, first_time = provider.get_catalog()
            second, second_time = provider.get_catalog()
            self.assertEqual(len(calls), 1)
            self.assertEqual(first, second)
            self.assertEqual(first_time, second_time)

    def test_expired_cache_is_used_when_upstream_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder) / "routes.json"
            cache.write_text(json.dumps({"fetched_at": "saved", "fetched_epoch": 1,
                "routes": [route.__dict__ if hasattr(route, "__dict__") else {
                    "route_id": route.route_id, "route_number": route.route_number,
                    "route_name": route.route_name, "from_stop_id": route.from_stop_id,
                    "from_stop": route.from_stop, "to_stop_id": route.to_stop_id,
                    "to_stop": route.to_stop} for route in parse_route_catalog(CATALOG)]}), encoding="utf-8")
            def fail(*_args):
                raise ProviderError("403 Forbidden")
            provider = NammaBmtcProvider(enabled=True, cache_path=cache, ttl_seconds=1, post_json=fail)
            routes, fetched_at = provider.get_catalog()
            self.assertEqual(fetched_at, "saved")
            self.assertEqual(len(routes), 2)
            self.assertIn("403", provider.status()["last_error"])

    def test_disabled_provider_makes_no_request(self):
        provider = NammaBmtcProvider(enabled=False)
        with self.assertRaises(ProviderError):
            provider.get_catalog()


if __name__ == "__main__":
    unittest.main()
