"""
WinterSafe AI - End-to-end HTTP acceptance tests.

Run locally:
    python scripts/acceptance_test.py

Run against AWS:
    python scripts/acceptance_test.py --base-url <API_URL>
"""

from __future__ import annotations

import argparse
from copy import deepcopy

from smoke_test_aws import request_json


INBOUND = "2026-12-20:WS-101"
ORIGINAL = "2026-12-20:WS-212"

TRIP_INPUT = {
    "corridor_id": "demo-fog-corridor-v1",
    "inbound_run_id": INBOUND,
    "onward_run_id": ORIGINAL,
    "interchange_station_id": "DEMO_JCT",
    "destination_station_id": "DEST_SOUTH",
    "transfer_preference": "standard",
    "mode": "replay",
}


class AcceptanceTests:

    def __init__(self, base_url):
        self.base = base_url.rstrip("/")
        self.passed = 0
        self.failed = 0

    def check(self, name, actual, expected):

        if actual == expected:
            self.passed += 1
            print(f"[PASS] {name}")

        else:
            self.failed += 1
            print(f"[FAIL] {name}")
            print(f"       Expected: {expected}")
            print(f"       Actual:   {actual}")

    def request(self, method, path, payload=None, token=None):

        return request_json(
            method,
            self.base + path,
            payload,
            token,
        )

    def create_trip(self, mode="replay", preference="standard"):

        payload = deepcopy(TRIP_INPUT)

        payload["mode"] = mode
        payload["transfer_preference"] = preference

        status, body = self.request(
            "POST",
            "/trips",
            payload,
        )

        self.check(
            f"Create {mode}/{preference} trip",
            status,
            201,
        )

        if status != 201:
            raise RuntimeError(body)

        self.check(
            "Synthetic data disclosure",
            body.get("is_synthetic"),
            True,
        )

        return (
            body["trip_id"],
            body["trip_token"],
            body,
        )

    def verify_decision(
        self,
        body,
        expected_status,
        expected_margin,
        expected_backup,
        expected_backup_margin,
    ):

        decision = body["decision"]

        original = decision["original_service"]

        candidate = decision.get(
            "recommended_candidate"
        ) or {}

        self.check(
            "Decision status",
            decision["status"],
            expected_status,
        )

        self.check(
            "Original margin",
            original["margin_minutes"],
            expected_margin,
        )

        self.check(
            "Recommended service",
            candidate.get("service_code"),
            expected_backup,
        )

        self.check(
            "Recommended margin",
            candidate.get("margin_minutes"),
            expected_backup_margin,
        )

    def replay_test(self):

        print("\n=== CANONICAL REPLAY ===")

        trip_id, token, body = self.create_trip()

        path = f"/trips/{trip_id}"

        expected = [
            ("on_track", 4, "WS-218", 10),
            ("at_risk", -4, "WS-218", 2),
            ("at_risk", -4, "WS-218", 2),
            ("likely_miss", -12, "WS-242", 18),
        ]

        for step, values in enumerate(expected):

            print(f"\nCheckpoint {step}")

            if step > 0:

                status, body = self.request(
                    "POST",
                    path + "/replay/advance",
                    {"target_step": step},
                    token,
                )

                self.check(
                    "Replay advance HTTP status",
                    status,
                    200,
                )

                if status != 200:
                    return

            self.check(
                "Replay step index",
                body["replay_state"]["step_index"],
                step,
            )

            self.verify_decision(body, *values)

        decision = body["decision"]

        withdrawn = decision.get(
            "withdrawn_candidate"
        ) or {}

        self.check(
            "Withdrawn service",
            withdrawn.get("service_code"),
            "WS-218",
        )

        self.check(
            "Previous backup margin",
            withdrawn.get("previous_margin_minutes"),
            2,
        )

        self.check(
            "Withdrawn backup margin",
            withdrawn.get("new_margin_minutes"),
            -6,
        )

        status, fetched = self.request(
            "GET",
            path,
            token=token,
        )

        self.check(
            "Reload final trip",
            status,
            200,
        )

        self.check(
            "Persisted final decision",
            fetched.get("decision"),
            decision,
        )

        status, _ = self.request(
            "POST",
            path + "/replay/advance",
            {"target_step": 1},
            token,
        )

        self.check(
            "Backward replay rejected",
            status,
            400,
        )

        status, _ = self.request(
            "POST",
            path + "/replay/advance",
            {"target_step": 4},
            token,
        )

        self.check(
            "Invalid checkpoint rejected",
            status,
            400,
        )

    def manual_test(self):

        print("\n=== MANUAL OBSERVATIONS ===")

        trip_id, token, body = self.create_trip(
            mode="manual"
        )

        path = f"/trips/{trip_id}"

        self.check(
            "Initial manual status",
            body["decision"]["status"],
            "status_unavailable",
        )

        first = {
            "run_id": INBOUND,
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

        status, body = self.request(
            "POST",
            path + "/updates",
            first,
            token,
        )

        self.check(
            "First manual observation accepted",
            status,
            200,
        )

        if status != 200:
            return

        self.verify_decision(
            body,
            "on_track",
            4,
            "WS-218",
            10,
        )

        status, _ = self.request(
            "POST",
            path + "/updates",
            first,
            token,
        )

        self.check(
            "Duplicate observation rejected",
            status,
            409,
        )

        second = deepcopy(first)

        second["observed_at"] = (
            "2026-12-20T17:49:00+05:30"
        )

        second["timing_bounds"] = {
            "earliest": "2026-12-20T17:56:00+05:30",
            "latest": "2026-12-20T18:02:00+05:30",
        }

        second["platform"] = "8"

        status, body = self.request(
            "POST",
            path + "/updates",
            second,
            token,
        )

        self.check(
            "Updated ETA and platform accepted",
            status,
            200,
        )

        if status != 200:
            return

        self.verify_decision(
            body,
            "likely_miss",
            -12,
            "WS-242",
            18,
        )

        status, _ = self.request(
            "POST",
            path + "/updates",
            first,
            token,
        )

        self.check(
            "Out-of-order observation rejected",
            status,
            409,
        )

        invalid = deepcopy(second)
        invalid["run_id"] = "INVALID-TRAIN"

        status, _ = self.request(
            "POST",
            path + "/updates",
            invalid,
            token,
        )

        self.check(
            "Unrelated train rejected",
            status,
            400,
        )

        cancelled = deepcopy(second)

        cancelled["observed_at"] = (
            "2026-12-20T17:50:00+05:30"
        )

        cancelled["train_state"] = "cancelled"
        cancelled["timing_bounds"] = None

        status, body = self.request(
            "POST",
            path + "/updates",
            cancelled,
            token,
        )

        self.check(
            "Inbound cancellation accepted",
            status,
            200,
        )

        if status != 200:
            return

        self.check(
            "Backup suppressed after inbound cancellation",
            body["decision"]["recommended_candidate"],
            None,
        )

        status, fetched = self.request(
            "GET",
            path,
            token=token,
        )

        self.check(
            "Manual decision reload",
            status,
            200,
        )

        self.check(
            "Manual decision persisted",
            fetched.get("decision"),
            body["decision"],
        )

    def extra_time_test(self):

        print("\n=== EXTRA WALKING TIME ===")

        _, _, body = self.create_trip(
            preference="extra_time"
        )

        self.verify_decision(
            body,
            "at_risk",
            -1,
            "WS-218",
            5,
        )

    def authentication_test(self):

        print("\n=== AUTHENTICATION AND VALIDATION ===")

        trip_id, token, _ = self.create_trip()

        path = f"/trips/{trip_id}"

        status, _ = self.request(
            "GET",
            path,
        )

        self.check(
            "Missing token rejected",
            status,
            401,
        )

        status, _ = self.request(
            "GET",
            path,
            token="invalid-token",
        )

        self.check(
            "Invalid token rejected",
            status,
            401,
        )

        status, _ = self.request(
            "POST",
            path + "/replay/advance",
            {"target_step": 1},
            "invalid-token",
        )

        self.check(
            "Unauthorized modification rejected",
            status,
            401,
        )

        status, _ = self.request(
            "GET",
            path,
            token=token,
        )

        self.check(
            "Valid token accepted",
            status,
            200,
        )

        status, _ = self.request(
            "GET",
            "/trips/nonexistent-trip",
            token=token,
        )

        self.check(
            "Unknown trip rejected",
            status,
            404,
        )

        status, _ = self.request(
            "POST",
            "/trips",
            {},
        )

        self.check(
            "Missing required trip fields rejected",
            status,
            400,
        )

        invalid = deepcopy(TRIP_INPUT)
        invalid["transfer_preference"] = "invalid"

        status, _ = self.request(
            "POST",
            "/trips",
            invalid,
        )

        self.check(
            "Invalid preference rejected",
            status,
            400,
        )

    def run(self):

        print("=" * 65)
        print("WINTERSAFE AI - HTTP ACCEPTANCE TESTS")
        print(f"Target: {self.base}")
        print("=" * 65)

        self.replay_test()
        self.manual_test()
        self.extra_time_test()
        self.authentication_test()

        print("\n" + "=" * 65)
        print("ACCEPTANCE TEST SUMMARY")
        print("=" * 65)

        print(f"Passed: {self.passed}")
        print(f"Failed: {self.failed}")
        print(f"Total:  {self.passed + self.failed}")

        if self.failed:
            print("\n[FAIL] Acceptance verification failed.")
            return 1

        print("\n[PASS] All HTTP acceptance checks passed.")
        return 0


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
    )

    args = parser.parse_args()

    return AcceptanceTests(args.base_url).run()


if __name__ == "__main__":
    raise SystemExit(main())