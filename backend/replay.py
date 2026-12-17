from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures" / "v1"


def load_fixture(name: str) -> dict[str, Any]:
    with (FIXTURES / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)


TIMETABLE = load_fixture("timetable.json")
REPLAY = load_fixture("demo_replay.json")
MOCKS = load_fixture("mock_api_responses.json")


def validate_trip_input(payload: dict[str, Any]) -> tuple[bool, str | None]:
    required = (
        "corridor_id", "inbound_run_id", "onward_run_id",
        "interchange_station_id", "destination_station_id",
        "transfer_preference", "mode",
    )
    missing = [key for key in required if key not in payload]
    if missing:
        return False, f"Missing required fields: {', '.join(missing)}"
    if payload["corridor_id"] != TIMETABLE["corridor_id"]:
        return False, "unsupported corridor_id"
    if payload["transfer_preference"] not in ("standard", "extra_time"):
        return False, "invalid transfer_preference"
    if payload["mode"] not in ("replay", "manual", "operator_replay"):
        return False, "invalid mode"
    if payload["interchange_station_id"] not in TIMETABLE["stations"]:
        return False, "unsupported interchange_station_id"
    if payload["destination_station_id"] not in TIMETABLE["stations"]:
        return False, "unsupported destination_station_id"
    return True, None


def replay_observations(step_index: int) -> list[dict[str, Any]]:
    checkpoint = REPLAY["checkpoints"][step_index]
    by_id = {item["observation_id"]: item for item in REPLAY["observations"]}
    return [deepcopy(by_id[item_id]) for item_id in checkpoint["active_observation_ids"]]


def replay_replacement(trip_id: str, step_index: int) -> tuple[dict[str, Any], dict[str, Any]]:
    state = deepcopy(REPLAY["checkpoints"][step_index])
    if step_index == 0:
        body = deepcopy(MOCKS["post_trips_response_201"])
        body.pop("trip_token", None)
    else:
        body = deepcopy(MOCKS["get_trip_responses_by_step"][step_index]["body"])

    body["trip_id"] = trip_id
    latest_alert = body.get("decision", {}).get("latest_alert")
    if latest_alert and "alert_id" in latest_alert:
        latest_alert["alert_id"] = (
            latest_alert["alert_id"]
            .replace("trip_demo_20261220_01", trip_id)
            .replace("trip_demo_01", trip_id)
        )
    body["replay_state"] = {
        "step_index": step_index,
        "total_steps": len(REPLAY["checkpoints"]),
        "step_id": state["step_id"],
        "synthetic_clock": state["evaluated_at"],
    }
    return body, state
