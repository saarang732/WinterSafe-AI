from __future__ import annotations

import unittest

from backend import app
from backend.store import MemoryStore


class TestBackendApi(unittest.TestCase):
    def setUp(self) -> None:
        app.STORE = MemoryStore()

    def event(self, method: str, path: str, body: dict | None = None, token: str | None = None):
        headers = {}
        if token:
            headers["authorization"] = f"Bearer {token}"
        return {
            "rawPath": path,
            "requestContext": {"http": {"method": method}},
            "headers": headers,
            "body": __import__("json").dumps(body) if body is not None else None,
        }

    def test_create_get_and_advance_replay(self) -> None:
        payload = {
            "corridor_id": "demo-fog-corridor-v1",
            "inbound_run_id": "2026-12-20:WS-101",
            "onward_run_id": "2026-12-20:WS-212",
            "interchange_station_id": "DEMO_JCT",
            "destination_station_id": "DEST_SOUTH",
            "transfer_preference": "standard",
            "mode": "replay",
        }
        created_response = app.handler(self.event("POST", "/trips", payload), None)
        self.assertEqual(created_response["statusCode"], 201)
        created = __import__("json").loads(created_response["body"])

        trip_id = created["trip_id"]
        token = created["trip_token"]
        get_response = app.handler(self.event("GET", f"/trips/{trip_id}", token=token), None)
        self.assertEqual(get_response["statusCode"], 200)

        for step in (1, 2, 3):
            response = app.handler(
                self.event("POST", f"/trips/{trip_id}/replay/advance", {"target_step": step}, token),
                None,
            )
            self.assertEqual(response["statusCode"], 200)
            body = __import__("json").loads(response["body"])
            self.assertEqual(body["replay_state"]["step_index"], step)

        final = body["decision"]
        self.assertEqual(final["status"], "likely_miss")
        self.assertEqual(final["recommended_candidate"]["service_code"], "WS-242")

    def test_duplicate_observation_returns_conflict(self) -> None:
        payload = {
            "corridor_id": "demo-fog-corridor-v1",
            "inbound_run_id": "2026-12-20:WS-101",
            "onward_run_id": "2026-12-20:WS-212",
            "interchange_station_id": "DEMO_JCT",
            "destination_station_id": "DEST_SOUTH",
            "transfer_preference": "standard",
            "mode": "replay",
        }
        created = __import__("json").loads(
            app.handler(self.event("POST", "/trips", payload), None)["body"]
        )
        trip_id = created["trip_id"]
        token = created["trip_token"]

        observation = {
            "run_id": "2026-12-20:WS-101",
            "stop_id": "DEMO_JCT",
            "observed_at": "2026-12-20T17:35:00+05:30",
            "source": "manual_rider",
            "timing_bounds": {
                "earliest": "2026-12-20T17:48:00+05:30",
                "latest": "2026-12-20T17:52:00+05:30",
            },
            "platform": "2",
            "train_state": "estimated",
        }
        response = app.handler(
            self.event("POST", f"/trips/{trip_id}/updates", observation, token),
            None,
        )
        self.assertEqual(response["statusCode"], 409)
        self.assertEqual(
            __import__("json").loads(response["body"])["error"],
            "stale_or_duplicate_observation",
        )

    def test_manual_update_returns_reference_decision(self) -> None:
        payload = {
            "corridor_id": "demo-fog-corridor-v1",
            "inbound_run_id": "2026-12-20:WS-101",
            "onward_run_id": "2026-12-20:WS-212",
            "interchange_station_id": "DEMO_JCT",
            "destination_station_id": "DEST_SOUTH",
            "transfer_preference": "standard",
            "mode": "manual",
        }
        created = __import__("json").loads(
            app.handler(self.event("POST", "/trips", payload), None)["body"]
        )
        trip_id = created["trip_id"]
        token = created["trip_token"]
        observation = {
            "run_id": "2026-12-20:WS-101",
            "stop_id": "DEMO_JCT",
            "observed_at": "2026-12-20T17:49:00+05:30",
            "source": "manual_rider",
            "timing_bounds": {
                "earliest": "2026-12-20T17:56:00+05:30",
                "latest": "2026-12-20T18:02:00+05:30",
            },
            "platform": "8",
            "train_state": "estimated",
        }
        response = app.handler(
            self.event("POST", f"/trips/{trip_id}/updates", observation, token),
            None,
        )
        self.assertEqual(response["statusCode"], 200)
        body = __import__("json").loads(response["body"])
        self.assertIn(body["decision"]["status"], ("on_track", "at_risk", "likely_miss", "status_unavailable"))
        self.assertEqual(body["decision"]["freshness"]["source"], "manual_rider")

    def test_monitor_advances_operator_replay(self) -> None:
        from backend.monitor import handler

        payload = {
            "corridor_id": "demo-fog-corridor-v1",
            "inbound_run_id": "2026-12-20:WS-101",
            "onward_run_id": "2026-12-20:WS-212",
            "interchange_station_id": "DEMO_JCT",
            "destination_station_id": "DEST_SOUTH",
            "transfer_preference": "standard",
            "mode": "operator_replay",
        }
        created = __import__("json").loads(
            app.handler(self.event("POST", "/trips", payload), None)["body"]
        )
        result = handler({}, type("Context", (), {"aws_request_id": "eb_test"})())
        self.assertEqual(result["evaluated_trips"], 1)
        trip = app.STORE.get(f"TRIP#{created['trip_id']}", "META")
        self.assertEqual(trip["replay_state"]["step_index"], 1)


if __name__ == "__main__":
    unittest.main()
