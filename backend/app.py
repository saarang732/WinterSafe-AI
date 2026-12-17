from __future__ import annotations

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


def _json_response(status: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": os.environ.get("CORS_ORIGIN", "*"),
            "Access-Control-Allow-Headers": "Content-Type,Authorization",
            "Access-Control-Allow-Methods": "OPTIONS,GET,POST",
        },
        "body": json.dumps(body),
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


def create_trip(payload: dict[str, Any]) -> dict[str, Any]:
    valid, error = validate_trip_input(payload)
    if not valid:
        raise ValueError(error)

    trip_id = f"trip_{uuid.uuid4().hex[:12]}"
    trip_token = secrets.token_urlsafe(32)
    body, state = replay_replacement(trip_id, 0)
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

    body, state = replay_replacement(trip_id, target)
    trip["replay_state"] = body["replay_state"]
    trip["decision"] = body["decision"]
    if hasattr(STORE, "put_trip"):
        STORE.put_trip(trip)
    else:
        STORE.put({"pk": f"TRIP#{trip_id}", "sk": "META", **trip})
    STORE.put_decision(trip_id, body["decision"], state)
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


def submit_update(trip_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    trip = STORE.get(f"TRIP#{trip_id}", "META")
    if not trip:
        return None, {"error": "trip_not_found"}

    required = ("run_id", "stop_id", "observed_at", "source", "timing_bounds", "platform", "train_state")
    missing = [key for key in required if key not in payload]
    if missing:
        return None, {"error": "invalid_observation", "message": f"Missing required fields: {', '.join(missing)}"}
    try:
        observed_at = _parse_aware(payload["observed_at"])
        bounds = payload.get("timing_bounds")
        if bounds is not None:
            earliest = _parse_aware(bounds["earliest"])
            latest = _parse_aware(bounds["latest"])
            if earliest > latest:
                return None, {"error": "invalid_observation", "message": "timing_bounds.earliest must not exceed latest"}
    except (KeyError, TypeError, ValueError) as exc:
        return None, {"error": "invalid_observation", "message": str(exc)}

    existing = STORE.get_snapshot(trip_id, payload["run_id"], payload["stop_id"]) if hasattr(STORE, "get_snapshot") else None
    if existing:
        prior = _parse_aware(existing["observed_at"])
        if observed_at <= prior:
            return None, {"error": "stale_or_duplicate_observation"}

    if hasattr(STORE, "put_snapshot_conditional"):
        accepted = STORE.put_snapshot_conditional(trip_id, payload)
    else:
        accepted = True
        STORE.put_snapshot(trip_id, payload)
    if not accepted:
        return None, {"error": "stale_or_duplicate_observation"}

    body, _ = replay_replacement(trip_id, 0)
    body["replay_state"] = {
        "step_index": 0,
        "total_steps": 4,
        "step_id": "manual_observation",
        "synthetic_clock": payload["observed_at"],
    }
    decision = body["decision"]
    from scripts.validate_fixtures import evaluate_reference, resolve_transfer_band, load_json

    bands = load_json("transfer_bands.json")
    onward_services = TIMETABLE["onward_services"]
    original_run_id = trip["onward_run_id"]
    result = evaluate_reference(
        observed_at,
        payload,
        onward_services,
        {},
        original_run_id,
        trip["interchange_station_id"],
        trip["transfer_preference"],
        bands,
    )

    def iso(value: datetime | None) -> str | None:
        return value.isoformat() if value else None

    original = next(service for service in onward_services if service["run_id"] == original_run_id)
    inbound = TIMETABLE["inbound_services"][0]
    _, transfer_min, transfer_max = resolve_transfer_band(
        bands,
        trip["interchange_station_id"],
        payload.get("platform"),
        original.get("scheduled_platform"),
        trip["transfer_preference"],
    )
    eta_raw = payload.get("timing_bounds")

    recommended = None
    if result.recommended_run_id:
        candidate = next(
            service for service in onward_services
            if service["run_id"] == result.recommended_run_id
        )
        candidate_category, candidate_min, candidate_max = resolve_transfer_band(
            bands,
            trip["interchange_station_id"],
            payload.get("platform"),
            candidate.get("scheduled_platform"),
            trip["transfer_preference"],
        )
        candidate_cutoff = (
            datetime.fromisoformat(candidate["scheduled_departure"]) -
            timedelta(minutes=candidate_max)
        )
        recommended = {
            "run_id": candidate["run_id"],
            "service_code": candidate["service_code"],
            "departure_scheduled": candidate["scheduled_departure"],
            "departure_window": {
                "earliest": candidate["scheduled_departure"],
                "latest": candidate["scheduled_departure"],
            },
            "departure_basis": "scheduled_assumption",
            "platform": candidate["scheduled_platform"],
            "transfer_band": {
                "category": candidate_category,
                "inbound_platform": payload.get("platform"),
                "onward_platform": candidate["scheduled_platform"],
                "min_minutes": candidate_min,
                "max_minutes": candidate_max,
                "extra_time_applied": trip["transfer_preference"] == "extra_time",
            },
            "arrival_cutoff": iso(candidate_cutoff),
            "margin_minutes": result.recommended_margin_minutes,
            "is_next_day": bool(candidate.get("is_next_day", False)),
            "is_provisional": result.recommended_is_provisional,
            "ticket_seat_status": "unverified",
            "selection_reason": "Earliest remaining candidate clearing the ready window.",
        }

    status_labels = {
        "on_track": "On track",
        "at_risk": "At risk",
        "likely_miss": "Likely miss",
        "status_unavailable": "Status unavailable",
    }
    decision["evaluated_at"] = payload["observed_at"]
    decision["status"] = result.status
    decision["status_label"] = status_labels[result.status]
    decision["freshness"] = {
        "state": result.freshness_state,
        "age_minutes": result.age_minutes,
        "observed_at": payload["observed_at"],
        "widening_applied_minutes": result.widening_applied_minutes,
        "source": payload["source"],
    }
    decision["inbound"] = {
        "run_id": payload["run_id"],
        "service_code": inbound["service_code"],
        "train_state": result.original_train_state,
        "platform": payload["platform"],
        "eta_raw": eta_raw,
        "eta_effective": eta_raw,
    }
    decision["transfer_band"] = {
        "category": result.transfer_category,
        "inbound_platform": payload["platform"],
        "onward_platform": original["scheduled_platform"],
        "min_minutes": result.transfer_min,
        "max_minutes": result.transfer_max,
        "extra_time_applied": trip["transfer_preference"] == "extra_time",
    }
    decision["ready_window"] = {
        "earliest": iso(result.ready_earliest),
        "latest": iso(result.ready_latest),
    }
    decision["original_service"] = {
        "run_id": original["run_id"],
        "service_code": original["service_code"],
        "departure_scheduled": original["scheduled_departure"],
        "departure_window": {
            "earliest": original["scheduled_departure"],
            "latest": original["scheduled_departure"],
        },
        "departure_basis": "scheduled_assumption",
        "platform": original["scheduled_platform"],
        "train_state": payload["train_state"],
        "arrival_cutoff": iso(result.arrival_cutoff),
        "margin_minutes": result.margin_minutes,
        "earliest_shortfall_minutes": max(0, -result.margin_minutes) if result.margin_minutes is not None else None,
    }
    decision["recommended_candidate"] = recommended
    decision["withdrawn_candidate"] = None
    decision["no_backup_message"] = result.no_backup_message
    decision["next_action"] = "Keep monitoring." if result.status == "on_track" else "Review the replacement."
    decision["headline"] = f"{status_labels[result.status]} for {original['service_code']}."
    decision["reason"] = "Decision computed from the normalized rider observation and v1 transfer interval."
    STORE.put_decision(trip_id, decision, body["replay_state"])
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
