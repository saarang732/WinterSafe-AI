#!/usr/bin/env python3
"""AWS API smoke test for WinterSafe AI Fog Mode (Dec 20 acceptance verification).

Uses Python stdlib only. Exercises:
  1. POST /trips (create replay or manual trip, capture bearer token)
  2. GET /trips/{id} (verify initial decision + is_synthetic disclosure)
  3. POST /trips/{id}/replay/advance (step through all replay frames)
  4. POST /trips/{id}/updates duplicate rejection check (409 Conflict)
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from typing import Any


def request_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    token: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Send an HTTP JSON request and return (status_code, parsed_json)."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url=url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return resp.status, body
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        parsed = json.loads(raw) if raw else {"raw": raw}
        return err.code, parsed


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test deployed WinterSafe Fog Mode API.")
    parser.add_argument("--base-url", required=True, help="API Gateway base URL, e.g. https://xxx.execute-api.ap-south-1.amazonaws.com")
    parser.add_argument("--mode", default="replay", choices=["replay", "operator_replay", "manual"])
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    # 1. Create trip
    trip_req = {
        "corridor_id": "demo-fog-corridor-v1",
        "inbound_run_id": "2026-12-20:WS-101",
        "onward_run_id": "2026-12-20:WS-212",
        "interchange_station_id": "DEMO_JCT",
        "destination_station_id": "DEST_SOUTH",
        "transfer_preference": "standard",
        "mode": args.mode,
    }
    status, created = request_json("POST", f"{base}/trips", trip_req)
    if status not in (200, 201):
        print(f"[FAIL] POST /trips returned {status}: {created}")
        return 1

    trip_id = created["trip_id"]
    token = created["trip_token"]
    print(f"[OK] Created trip {trip_id} (mode={args.mode})")

    # 2. Reload trip
    status, fetched = request_json("GET", f"{base}/trips/{trip_id}", token=token)
    if status != 200 or not fetched.get("is_synthetic"):
        print(f"[FAIL] GET /trips/{trip_id} returned {status}: {fetched}")
        return 1
    print(f"[OK] Reloaded trip: status={fetched['decision']['status']}")

    # 3. Advance replay frames if in replay mode
    if args.mode in ("replay", "operator_replay"):
        for step in (1, 2, 3):
            status, adv = request_json(
                "POST",
                f"{base}/trips/{trip_id}/replay/advance",
                {"target_step": step},
                token=token,
            )
            if status != 200:
                print(f"[FAIL] Advance to step {step} returned {status}: {adv}")
                return 1
            dec = adv["decision"]
            rec = dec["recommended_candidate"]["service_code"] if dec.get("recommended_candidate") else None
            wdr = dec["withdrawn_candidate"]["service_code"] if dec.get("withdrawn_candidate") else None
            print(f"[OK] Step {step}: status={dec['status']} rec={rec} withdrawn={wdr}")

        if adv["decision"]["status"] != "likely_miss" or adv["decision"]["recommended_candidate"]["service_code"] != "WS-242":
            print("[FAIL] Final replay frame did not switch to WS-242 on likely_miss")
            return 1

    # 4. Duplicate observation monotonicity test
    obs = {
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
    status, dup = request_json("POST", f"{base}/trips/{trip_id}/updates", obs, token=token)
    if args.mode in ("replay", "operator_replay") and status != 409:
        print(f"[FAIL] Expected 409 on duplicate 17:49 observation, got {status}: {dup}")
        return 1
    print(f"[OK] Monotonicity check returned expected HTTP {status}")

    print("[PASS] AWS API smoke test succeeded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
