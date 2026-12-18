from __future__ import annotations
from datetime import datetime
from .decision_builder import build_decision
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
    inbound_service = next(
        (
            service
            for service in TIMETABLE["inbound_services"]
            if service["run_id"] == payload["inbound_run_id"]
        ),
        None,
    )

    if inbound_service is None:
        return False, "unsupported inbound_run_id"

    onward_service = next(
        (
            service
            for service in TIMETABLE["onward_services"]
            if service["run_id"] == payload["onward_run_id"]
        ),
        None,
    )

    if onward_service is None:
        return False, "unsupported onward_run_id"

    if (
        inbound_service["interchange_station_id"]
        != payload["interchange_station_id"]
    ):
        return False, "invalid inbound interchange"

    if (
        onward_service["origin_station_id"]
        != payload["interchange_station_id"]
    ):
        return False, "invalid onward origin"

    if (
        onward_service["destination_station_id"]
        != payload["destination_station_id"]
    ):
        return False, "invalid onward destination"
    return True, None


def replay_observations(step_index: int) -> list[dict[str, Any]]:
    checkpoint = REPLAY["checkpoints"][step_index]
    by_id = {item["observation_id"]: item for item in REPLAY["observations"]}
    return [deepcopy(by_id[item_id]) for item_id in checkpoint["active_observation_ids"]]

def latest_observations(
    observations,
    evaluated_at,
    station_id,
):
    """
    Select the latest valid observation for each
    train at the interchange station.
    """

    if isinstance(evaluated_at, str):
        evaluated_at = datetime.fromisoformat(
            evaluated_at
        )

    latest_by_run = {}

    for obs in observations:

        if obs["stop_id"] != station_id:
            continue

        observed_at = datetime.fromisoformat(
            obs["observed_at"]
        )

        if observed_at > evaluated_at:
            continue

        run_id = obs["run_id"]

        previous = latest_by_run.get(run_id)

        if previous is None:
            latest_by_run[run_id] = obs
            continue

        previous_time = datetime.fromisoformat(
            previous["observed_at"]
        )

        if observed_at > previous_time:
            latest_by_run[run_id] = obs

    return latest_by_run

def replay_replacement(
    trip_id: str,
    step_index: int,
    trip_input=None,
) -> tuple[dict[str, Any], dict[str, Any]]:

    trip = (
        trip_input
        if trip_input is not None
        else REPLAY["trip_input"]
    )

    state = deepcopy(
        REPLAY["checkpoints"][step_index]
    )

    # Compute all preceding checkpoints so that
    # backup withdrawal works even when the user
    # jumps directly to a later replay step.

    decision = None

    for index in range(step_index + 1):

        decision = compute_replay_decision(
            step_index=index,
            previous_decision=decision,
            trip_input=trip,
        )

    # Temporary compatibility with the existing
    # alert demonstration and AWS monitor.
    # No mathematical decisions are copied.

    if (
        trip["transfer_preference"] == "standard"
        and trip["mode"] in (
            "replay",
            "operator_replay",
        )
        and all(
            trip[key] == REPLAY["trip_input"][key]
            for key in (
                "corridor_id",
                "inbound_run_id",
                "onward_run_id",
                "interchange_station_id",
                "destination_station_id",
            )
        )
    ):

        reference = MOCKS[
            "get_trip_responses_by_step"
        ][step_index]["body"]["decision"]

        decision["alert_episode"] = deepcopy(
            reference["alert_episode"]
        )

        decision["latest_alert"] = deepcopy(
            reference["latest_alert"]
        )

        if decision["latest_alert"]:

            alert = decision["latest_alert"]

            alert["alert_id"] = (
                alert["alert_id"]
                .replace(
                    "trip_demo_20261220_01",
                    trip_id,
                )
                .replace(
                    "trip_demo_01",
                    trip_id,
                )
            )

            alert["message"] = decision["reason"]

    else:

        decision["alert_episode"] = {
            "episode_id": "ep_0",
            "state": "none",
            "consecutive_risk_checks": 0,
            "consecutive_ontrack_checks": 0,
            "last_recommended_run_id": None,
        }

        decision["latest_alert"] = None

    station_id = trip["interchange_station_id"]

    destination_id = trip["destination_station_id"]

    body = {
        "trip_id": trip_id,

        "is_synthetic": True,

        "mode": trip["mode"],

        "corridor_id": trip["corridor_id"],

        "interchange_station": {
            "station_id": station_id,
            "name": TIMETABLE["stations"][
                station_id
            ]["name"],
        },

        "destination_station": {
            "station_id": destination_id,
            "name": TIMETABLE["stations"][
                destination_id
            ]["name"],
        },

        "transfer_preference": (
            trip["transfer_preference"]
        ),

        "replay_state": {
            "step_index": step_index,

            "total_steps": len(
                REPLAY["checkpoints"]
            ),

            "step_id": state["step_id"],

            "synthetic_clock": (
                state["evaluated_at"]
            ),
        },

        "decision": decision,
    }

    return body, state

def compute_replay_decision(
    step_index,
    previous_decision=None,
    trip_input=None,
):
    """
    Compute a replay decision directly from
    timetable and observation fixtures.

    Does not read predefined mathematical
    decisions from mock API responses.
    """

    trip = (
        trip_input
        if trip_input is not None
        else REPLAY["trip_input"]
    )

    checkpoint = REPLAY["checkpoints"][
        step_index
    ]

    evaluated_at = datetime.fromisoformat(
        checkpoint["evaluated_at"]
    )

    observations = replay_observations(
        step_index
    )

    latest = latest_observations(
        observations,
        evaluated_at,
        trip["interchange_station_id"],
    )

    inbound_obs = latest.get(
        trip["inbound_run_id"]
    )

    onward_obs = {
        run_id: obs
        for run_id, obs in latest.items()
        if run_id != trip["inbound_run_id"]
    }

    inbound_service = next(
        service
        for service in TIMETABLE[
            "inbound_services"
        ]
        if service["run_id"]
        == trip["inbound_run_id"]
    )

    decision = build_decision(
        evaluated_at=evaluated_at,

        inbound_obs=inbound_obs,

        inbound_service=inbound_service,

        onward_services=TIMETABLE[
            "onward_services"
        ],

        onward_obs_by_run=onward_obs,

        original_run_id=trip[
            "onward_run_id"
        ],

        station_id=trip[
            "interchange_station_id"
        ],

        transfer_preference=trip[
            "transfer_preference"
        ],

        previous_decision=previous_decision,
    )

    return decision