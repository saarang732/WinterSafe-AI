from __future__ import annotations
from decimal import Decimal
from .decision_builder import build_decision
import hashlib
import json
import os
import secrets
import uuid
from copy import deepcopy
from datetime import datetime, timedelta
from typing import Any

from .replay import (
    MOCKS,
    REPLAY,
    TIMETABLE,
    replay_observations,
    replay_replacement,
    validate_trip_input,
)


def _store():
    if os.environ.get("TABLE_NAME"):
        from .store import DynamoStore
        return DynamoStore()
    from .store import MemoryStore
    return MemoryStore()


STORE = _store()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _json_default(value):
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)

        return float(value)

    raise TypeError(
        f"Object of type {type(value).__name__} "
        "is not JSON serializable"
    )


def _json_response(status: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": os.environ.get("CORS_ORIGIN", "*"),
            "Access-Control-Allow-Headers": "Content-Type,Authorization",
            "Access-Control-Allow-Methods": "OPTIONS,GET,POST",
        },
        "body": json.dumps(body, default=_json_default),
    }

def _event_path(event: dict[str, Any]) -> str:
    return event.get("rawPath") or event.get("path") or "/"


def _event_method(event: dict[str, Any]) -> str:
    return event.get("requestContext", {}).get("http", {}).get("method") or event.get("httpMethod") or "GET"


def _event_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body")
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("JSON body must be an object")
    return parsed


def _bearer_token(event: dict[str, Any]) -> str | None:
    headers = {str(key).lower(): value for key, value in event.get("headers", {}).items()}
    authorization = headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def _authorized_trip(event: dict[str, Any], trip_id: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    item = STORE.get(f"TRIP#{trip_id}", "META")
    if not item:
        return None, _json_response(404, {"error": "trip_not_found"})
    supplied = _bearer_token(event)
    if not supplied or item.get("trip_token_hash") != token_hash(supplied):
        return None, _json_response(401, {"error": "unauthorized"})
    return item, None


def _replace_trip_id(body: dict[str, Any], trip_id: str) -> dict[str, Any]:
    result = deepcopy(body)
    result["trip_id"] = trip_id
    latest_alert = result.get("decision", {}).get("latest_alert")
    if latest_alert:
        latest_alert["alert_id"] = latest_alert["alert_id"].replace("trip_demo_20261220_01", trip_id)
    return result


def _parse_aware(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError(f"Timestamp must be timezone-aware: {value}")
    return parsed

def _trip_services(trip):
    station_id = trip["interchange_station_id"]
    destination_id = trip["destination_station_id"]

    inbound_service = next(
        service
        for service in TIMETABLE["inbound_services"]
        if service["run_id"] == trip["inbound_run_id"]
    )

    onward_services = [
        service
        for service in TIMETABLE["onward_services"]
        if (
            service["origin_station_id"] == station_id
            and service["destination_station_id"] == destination_id
        )
    ]

    return inbound_service, onward_services


def _get_observation(trip_id, run_id, station_id):
    snapshot = STORE.get_snapshot(
        trip_id,
        run_id,
        station_id,
    )

    if snapshot is None:
        return None

    return snapshot.get("observation")


def _attach_manual_alert_fields(decision):
    decision["alert_episode"] = {
        "episode_id": "ep_0",
        "state": "none",
        "consecutive_risk_checks": 0,
        "consecutive_ontrack_checks": 0,
        "last_recommended_run_id": None,
    }

    decision["latest_alert"] = None

    return decision


def _build_trip_response(
    trip_id,
    trip,
    decision,
    replay_state,
):
    station_id = trip["interchange_station_id"]
    destination_id = trip["destination_station_id"]

    return {
        "trip_id": trip_id,
        "is_synthetic": True,
        "mode": trip["mode"],
        "corridor_id": trip["corridor_id"],

        "interchange_station": {
            "station_id": station_id,
            "name": TIMETABLE["stations"][station_id]["name"],
        },

        "destination_station": {
            "station_id": destination_id,
            "name": TIMETABLE["stations"][destination_id]["name"],
        },

        "transfer_preference": trip["transfer_preference"],
        "replay_state": replay_state,
        "decision": decision,
    }


def _manual_decision(
    trip_id,
    trip,
    evaluated_at,
    previous_decision=None,
):
    inbound_service, onward_services = _trip_services(trip)

    station_id = trip["interchange_station_id"]

    inbound_obs = _get_observation(
        trip_id,
        trip["inbound_run_id"],
        station_id,
    )

    onward_obs = {}

    for service in onward_services:
        run_id = service["run_id"]

        observation = _get_observation(
            trip_id,
            run_id,
            station_id,
        )

        if observation is not None:
            onward_obs[run_id] = observation

    decision = build_decision(
        evaluated_at=evaluated_at,
        inbound_obs=inbound_obs,
        inbound_service=inbound_service,
        onward_services=onward_services,
        onward_obs_by_run=onward_obs,
        original_run_id=trip["onward_run_id"],
        station_id=station_id,
        transfer_preference=trip["transfer_preference"],
        previous_decision=previous_decision,
    )

    return _attach_manual_alert_fields(decision)

def create_trip(payload: dict[str, Any]) -> dict[str, Any]:
    valid, error = validate_trip_input(payload)
    if not valid:
        raise ValueError(error)

    trip_id = f"trip_{uuid.uuid4().hex[:12]}"
    trip_token = secrets.token_urlsafe(32)
    if payload["mode"] == "manual":

        evaluated_at = _parse_aware(
            REPLAY["checkpoints"][0]["evaluated_at"]
        )

        decision = _manual_decision(
            trip_id=trip_id,
            trip=payload,
            evaluated_at=evaluated_at,
        )

        replay_state = {
            "step_index": 0,
            "total_steps": len(REPLAY["checkpoints"]),
            "step_id": "manual_initial",
            "synthetic_clock": evaluated_at.isoformat(),
        }

        body = _build_trip_response(
            trip_id,
            payload,
            decision,
            replay_state,
        )

        state = replay_state

    else:

        body, state = replay_replacement(
            trip_id,
            0,
            trip_input=payload,
        )
    trip_item = {
        "trip_id": trip_id,
        "trip_token_hash": token_hash(trip_token),
        **payload,
        "replay_state": body["replay_state"],
        "decision": body["decision"],
    }
    if hasattr(STORE, "put_trip"):
        STORE.put_trip(trip_item)
    else:
        STORE.put({"pk": f"TRIP#{trip_id}", "sk": "META", **trip_item})
    STORE.put_decision(trip_id, body["decision"], trip_item["replay_state"])

    if payload["mode"] in ("replay", "operator_replay"):
        for observation in replay_observations(0):
            STORE.put_snapshot(trip_id, observation)

    body["trip_token"] = trip_token
    return body


def advance_replay(trip_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    trip = STORE.get(f"TRIP#{trip_id}", "META")
    if not trip:
        return None, {"error": "trip_not_found"}
    if trip["mode"] not in ("replay", "operator_replay"):
        return None, {"error": "replay_not_supported"}

    replay_state = trip.get("replay_state") or {}
    current = int(replay_state.get("step_index", 0))
    target = payload.get("target_step")
    if target is None:
        target = current + 1
    target = int(target)
    if target < 0 or target >= 4:
        return None, {"error": "invalid_target_step"}
    if target < current:
        return None, {"error": "replay_can_only_advance"}

    body, state = replay_replacement(trip_id, target, trip_input=trip)
    trip["replay_state"] = body["replay_state"]
    trip["decision"] = body["decision"]
    if hasattr(STORE, "put_trip"):
        STORE.put_trip(trip)
    else:
        STORE.put({"pk": f"TRIP#{trip_id}", "sk": "META", **trip})
    STORE.put_decision(trip_id, body["decision"], body["replay_state"])
    for observation in replay_observations(target):
        if hasattr(STORE, "get_snapshot"):
            existing = STORE.get_snapshot(trip_id, observation["run_id"], observation["stop_id"])
            if existing and existing.get("observed_at_epoch_ms", 0) >= int(datetime.fromisoformat(observation["observed_at"]).timestamp() * 1000):
                continue
        if hasattr(STORE, "put_snapshot_conditional"):
            STORE.put_snapshot_conditional(trip_id, observation)
        else:
            STORE.put_snapshot(trip_id, observation)
    return body, None

def _validate_observation(trip, payload):

    required = (
        "run_id",
        "stop_id",
        "observed_at",
        "source",
        "timing_bounds",
        "platform",
        "train_state",
    )

    missing = [
        key for key in required
        if key not in payload
    ]

    if missing:
        raise ValueError(
            "Missing required fields: "
            + ", ".join(missing)
        )

    inbound_service, onward_services = _trip_services(trip)

    valid_runs = {
        inbound_service["run_id"]
    }

    valid_runs.update(
        service["run_id"]
        for service in onward_services
    )

    if payload["run_id"] not in valid_runs:
        raise ValueError(
            "Unknown or unrelated run_id"
        )

    if payload["stop_id"] != trip["interchange_station_id"]:
        raise ValueError(
            "Observation must refer to the interchange station"
        )

    valid_states = (
        "estimated",
        "arrived",
        "departed",
        "cancelled",
        "unavailable",
    )

    if payload["train_state"] not in valid_states:
        raise ValueError("Invalid train_state")

    valid_sources = (
        "manual_rider",
        "synthetic_replay",
        "scheduled_timetable",
        "operator_seed",
    )

    if payload["source"] not in valid_sources:
        raise ValueError("Invalid observation source")

    platform = payload["platform"]

    if platform is not None and not isinstance(platform, str):
        raise ValueError(
            "Platform must be a string or null"
        )

    observed_at = _parse_aware(
        payload["observed_at"]
    )

    bounds = payload["timing_bounds"]
    train_state = payload["train_state"]

    if bounds is None:

        if train_state not in (
            "cancelled",
            "unavailable",
        ):
            raise ValueError(
                "Timing bounds are required for this train state"
            )

    else:

        earliest = _parse_aware(bounds["earliest"])
        latest = _parse_aware(bounds["latest"])

        if earliest > latest:
            raise ValueError(
                "Earliest timing must not exceed latest timing"
            )

        if train_state in ("arrived", "departed"):

            if earliest != latest:
                raise ValueError(
                    "Actual arrival or departure requires identical timing bounds"
                )

            if earliest > observed_at:
                raise ValueError(
                    "Actual event cannot occur after observation time"
                )

    return observed_at

def submit_update(
    trip_id: str,
    payload: dict[str, Any],
) -> tuple[
    dict[str, Any] | None,
    dict[str, Any] | None,
]:

    trip = STORE.get(
        f"TRIP#{trip_id}",
        "META",
    )

    if not trip:
        return None, {
            "error": "trip_not_found"
        }

    try:
        observed_at = _validate_observation(
            trip,
            payload,
        )

    except (KeyError, TypeError, ValueError) as exc:
        return None, {
            "error": "invalid_observation",
            "message": str(exc),
        }

    existing = STORE.get_snapshot(
        trip_id,
        payload["run_id"],
        payload["stop_id"],
    )

    if existing:

        previous_time = _parse_aware(
            existing["observed_at"]
        )

        if observed_at <= previous_time:
            return None, {
                "error": "stale_or_duplicate_observation"
            }

    previous_decision = STORE.get_decision(
        trip_id
    )

    accepted = STORE.put_snapshot_conditional(
        trip_id,
        payload,
    )

    if not accepted:
        return None, {
            "error": "stale_or_duplicate_observation"
        }

    evaluated_at = observed_at

    if previous_decision:

        previous_evaluation = previous_decision.get(
            "evaluated_at"
        )

        if previous_evaluation:
            evaluated_at = max(
                evaluated_at,
                _parse_aware(previous_evaluation),
            )

    decision = _manual_decision(
        trip_id=trip_id,
        trip=trip,
        evaluated_at=evaluated_at,
        previous_decision=previous_decision,
    )

    previous_state = trip.get("replay_state") or {}

    replay_state = {
        "step_index": int(
            previous_state.get("step_index", 0)
        ),
        "total_steps": len(REPLAY["checkpoints"]),
        "step_id": "manual_observation",
        "synthetic_clock": evaluated_at.isoformat(),
    }

    trip["replay_state"] = replay_state
    trip["decision"] = decision

    STORE.put_trip(trip)

    STORE.put_decision(
        trip_id,
        decision,
        replay_state,
    )

    body = _build_trip_response(
        trip_id,
        trip,
        decision,
        replay_state,
    )

    return body, None


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    if event.get("requestContext", {}).get("http", {}).get("method") == "OPTIONS":
        return _json_response(204, {})
    method = _event_method(event)
    path = _event_path(event)

    if method == "POST" and path == "/trips":
        try:
            payload = _event_body(event)
            body = create_trip(payload)
            return _json_response(201, body)
        except (json.JSONDecodeError, ValueError) as exc:
            return _json_response(400, {"error": "invalid_request", "message": str(exc)})

    if path.startswith("/trips/"):
        parts = [part for part in path.split("/") if part]
        if len(parts) >= 2:
            trip_id = parts[1]
            trip, auth_error = _authorized_trip(event, trip_id)
            if auth_error:
                return auth_error

            if method == "GET" and len(parts) == 2:
                decision = STORE.get_decision(trip_id)
                replay_state = trip.get("replay_state") or {}
                if not decision:
                    return _json_response(404, {"error": "decision_not_found"})
                body = {
                    "trip_id": trip_id,
                    "is_synthetic": True,
                    "mode": trip["mode"],
                    "corridor_id": trip["corridor_id"],
                    "interchange_station": {
                        "station_id": trip["interchange_station_id"],
                        "name": TIMETABLE["stations"][trip["interchange_station_id"]]["name"],
                    },
                    "destination_station": {
                        "station_id": trip["destination_station_id"],
                        "name": TIMETABLE["stations"][trip["destination_station_id"]]["name"],
                    },
                    "transfer_preference": trip["transfer_preference"],
                    "replay_state": replay_state,
                    "decision": decision,
                }
                return _json_response(200, body)

            if method == "POST" and len(parts) == 3 and parts[2] == "updates":
                try:
                    body, error = submit_update(trip_id, _event_body(event))
                    if error:
                        status = 409 if error["error"] == "stale_or_duplicate_observation" else 400
                        return _json_response(status, error)
                    return _json_response(200, body)
                except (json.JSONDecodeError, ValueError) as exc:
                    return _json_response(400, {"error": "invalid_request", "message": str(exc)})

            if method == "POST" and len(parts) == 4 and parts[2] == "replay" and parts[3] == "advance":
                try:
                    body, error = advance_replay(trip_id, _event_body(event))
                    if error:
                        status = 404 if error["error"] == "trip_not_found" else 400
                        return _json_response(status, error)
                    return _json_response(200, body)
                except (json.JSONDecodeError, ValueError) as exc:
                    return _json_response(400, {"error": "invalid_request", "message": str(exc)})

    return _json_response(404, {"error": "not_found"})
