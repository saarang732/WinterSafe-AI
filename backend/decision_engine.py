#!/usr/bin/env python3
"""WinterSafe AI production decision engine.

Provides deterministic, uncertainty-aware train connection
evaluation, platform-specific transfer estimation,
observation freshness handling and backup selection.

The engine is independent of AWS, databases and HTTP APIs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "fixtures" / "v1"


def load_json(name: str) -> dict[str, Any]:
    """Load a JSON fixture file from fixtures/v1."""
    path = FIXTURES_DIR / name
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def parse_ist(value: str) -> datetime:
    """Parse an ISO-8601 timestamp and ensure it carries an explicit timezone offset."""
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp must be timezone-aware: {value}")
    return dt


def minutes_between(
    later: datetime,
    earlier: datetime,
) -> int:
    """Return whole minutes, rounded down conservatively."""
    seconds = (later - earlier).total_seconds()
    return int(seconds // 60)


def resolve_transfer_band(
    bands_cfg: dict[str, Any],
    station_id: str,
    inbound_platform: str | None,
    onward_platform: str | None,
    transfer_preference: str,
) -> tuple[str, int, int]:
    """Resolve [T_l, T_u] in minutes for a platform pair and rider preference."""
    bands = bands_cfg["bands_minutes"]
    if not inbound_platform or not onward_platform:
        category = "unknown_platform"
    elif inbound_platform == onward_platform:
        category = "same_platform"
    else:
        pair_key = f"{inbound_platform}->{onward_platform}"
        pairs = bands_cfg["station_platform_pairs"].get(station_id, {})
        category = pairs.get(pair_key, "unknown_platform")

    low = int(bands[category]["min"])
    high = int(bands[category]["max"])
    if transfer_preference == "extra_time":
        extra = int(bands_cfg["extra_time_addition_minutes"])
        low += extra
        high += extra
    return category, low, high


@dataclass(frozen=True)
class EvalResult:
    """Minimal reference evaluation result for fixture verification and benchmarking."""

    freshness_state: str
    age_minutes: int | None
    widening_applied_minutes: int
    transfer_category: str
    transfer_min: int
    transfer_max: int
    ready_earliest: datetime | None
    ready_latest: datetime | None
    arrival_cutoff: datetime | None
    margin_minutes: int | None
    status: str
    departure_basis: str
    original_train_state: str
    recommended_run_id: str | None
    recommended_margin_minutes: int | None
    recommended_is_next_day: bool
    recommended_is_provisional: bool
    no_backup_message: str | None


def resolve_onward_departure(
    service: dict[str, Any],
    onward_obs: dict[str, Any] | None,
    evaluated_at: datetime,
    stale_max_age: int,
) -> tuple[datetime | None, datetime | None, str, str, str | None]:
    """Return (dep_l, dep_u, basis, train_state, platform) enforcing stale-delay guard."""
    sched_dep = parse_ist(service["scheduled_departure"])
    platform = service.get("scheduled_platform")

    if onward_obs is not None:
        obs_at = parse_ist(onward_obs["observed_at"])
        if obs_at > evaluated_at:
            return (
                sched_dep,
                sched_dep,
                "scheduled_assumption",
                "estimated",
                platform,
            )
        obs_age = (
            evaluated_at - obs_at
        ).total_seconds() / 60
        state = onward_obs["train_state"]
        if onward_obs.get("platform") is not None:
            platform = onward_obs["platform"]

        if state == "cancelled":
            return None, None, "cancelled", "cancelled", platform
        if state == "departed":
            bounds = onward_obs.get("timing_bounds")
            if bounds:
                return (
                    parse_ist(bounds["earliest"]),
                    parse_ist(bounds["latest"]),
                    "actual_departed",
                    "departed",
                    platform,
                )
            return sched_dep, sched_dep, "actual_departed", "departed", platform

        # Only honor an onward delay estimate if the observation has not expired (> 25 min).
        if obs_age <= stale_max_age and onward_obs.get("timing_bounds"):
            dep_l = parse_ist(onward_obs["timing_bounds"]["earliest"])
            dep_u = parse_ist(onward_obs["timing_bounds"]["latest"])
            return dep_l, dep_u, "observed_estimate", state, platform

    return sched_dep, sched_dep, "scheduled_assumption", "estimated", platform

def is_matching_route(
    candidate,
    original,
    station_id,
):
    """Check that a backup serves the same route."""

    origin = candidate.get("origin_station_id")
    destination = candidate.get("destination_station_id")
    original_destination = original.get(
        "destination_station_id"
    )

    if origin is not None and origin != station_id:
        return False

    if (
        destination is not None
        and original_destination is not None
        and destination != original_destination
    ):
        return False

    return True

def evaluate_trip(
    evaluated_at: datetime,
    inbound_obs: dict[str, Any] | None,
    onward_services: list[dict[str, Any]],
    onward_obs_by_run: dict[str, dict[str, Any]],
    original_run_id: str,
    station_id: str,
    transfer_preference: str,
    bands_cfg: dict[str, Any],
) -> EvalResult:
    """Reference interval evaluator implementing Section 4 of the Fog Mode spec."""
    freshness_cfg = bands_cfg["freshness_policy"]
    fresh_max = int(freshness_cfg["fresh_max_age_minutes"])
    stale_max = int(freshness_cfg["stale_max_age_minutes"])
    widen_min = int(freshness_cfg["stale_late_widening_minutes"])

    orig_service = next(s for s in onward_services if s["run_id"] == original_run_id)
    orig_dep_l, orig_dep_u, orig_basis, orig_state, orig_plat = resolve_onward_departure(
        orig_service, onward_obs_by_run.get(original_run_id), evaluated_at, stale_max
    )

    in_plat = inbound_obs.get("platform") if inbound_obs else None
    t_cat, t_min, t_max = resolve_transfer_band(
        bands_cfg, station_id, in_plat, orig_plat, transfer_preference
    )

    # Freshness and inbound effective bounds
    if ( inbound_obs is None or inbound_obs["train_state"] in ( "unavailable", "cancelled", ) ):
        freshness_state = "unavailable"
        age_min = None
        widening = 0
        eta_l = eta_u = None
        is_actual_arrival = False
    elif inbound_obs["train_state"] == "arrived":
        obs_at = parse_ist(inbound_obs["observed_at"])
        age_min = 0
        freshness_state = "fresh"
        widening = 0
        actual = parse_ist(inbound_obs["timing_bounds"]["earliest"])
        eta_l = eta_u = actual
        is_actual_arrival = True
    else:
        obs_at = parse_ist(inbound_obs["observed_at"])
        exact_age = (
            evaluated_at - obs_at
        ).total_seconds() / 60

        age_min = int(exact_age)
        if exact_age < 0:
            raise ValueError(f"Observation {obs_at} is in the future vs {evaluated_at}")
        raw_l = parse_ist(inbound_obs["timing_bounds"]["earliest"])
        raw_u = parse_ist(inbound_obs["timing_bounds"]["latest"])
        is_actual_arrival = False
        if exact_age <= fresh_max:
            freshness_state = "fresh"
            widening = 0
            eta_l, eta_u = raw_l, raw_u
        elif exact_age <= stale_max:
            freshness_state = "stale"
            widening = widen_min
            eta_l = raw_l
            eta_u = raw_u + timedelta(minutes=widening)
        else:
            freshness_state = "expired"
            widening = 0
            eta_l = eta_u = None

    ready_l = eta_l + timedelta(minutes=t_min) if eta_l is not None else None
    ready_u = eta_u + timedelta(minutes=t_max) if eta_u is not None else None

    if orig_state == "cancelled" or orig_dep_l is None or orig_dep_u is None:
        cutoff = None
        margin = None
        status = "likely_miss"
    elif ready_l is None or ready_u is None:
        cutoff = orig_dep_l - timedelta(minutes=t_max)
        margin = None
        status = "status_unavailable"
    else:
        cutoff = orig_dep_l - timedelta(minutes=t_max)
        margin = minutes_between(orig_dep_l, ready_u)
        if orig_dep_l <= evaluated_at or orig_state == "departed":
            status = "likely_miss"
        elif ready_u <= orig_dep_l:
            status = "on_track"
        elif ready_l > orig_dep_u and (freshness_state == "fresh" or is_actual_arrival):
            status = "likely_miss"
        else:
            status = "at_risk"

    # Candidate backup selection
    # Candidate backup selection
    rec_run_id: str | None = None
    rec_margin: int | None = None
    rec_next_day = False
    rec_provisional = False
    best_departure = None
    inbound_cancelled = (
        inbound_obs is not None
        and inbound_obs["train_state"] == "cancelled"
    )

    for cand in onward_services:
        if inbound_cancelled:
            break
        if cand["run_id"] == original_run_id:
            continue
        if not is_matching_route(cand, orig_service, station_id):
            continue

        dep_l, dep_u, _, c_state, c_plat = (
            resolve_onward_departure(
                cand,
                onward_obs_by_run.get(cand["run_id"]),
                evaluated_at,
                stale_max,
            )
        )

        if c_state in ("cancelled", "departed"):
            continue

        if dep_l is None or dep_l <= evaluated_at:
            continue

        if (
            best_departure is not None
            and dep_l >= best_departure
        ):
            continue

        # Arrival information is unavailable.
        # Recommend only as a provisional option.
        if eta_u is None:
            rec_run_id = cand["run_id"]
            rec_margin = None
            rec_next_day = bool(
                cand.get("is_next_day", False)
            )
            rec_provisional = True
            best_departure = dep_l
            continue

        _, ct_min, ct_max = resolve_transfer_band(
            bands_cfg,
            station_id,
            in_plat,
            c_plat,
            transfer_preference,
        )

        cand_ready_u = eta_u + timedelta(
            minutes=ct_max
        )

        if dep_l >= cand_ready_u:
            rec_run_id = cand["run_id"]

            rec_margin = minutes_between(
                dep_l, cand_ready_u
            )

            rec_next_day = bool(
                cand.get("is_next_day", False)
            )

            rec_provisional = False
            best_departure = dep_l

    if inbound_cancelled:
        no_backup_msg = (
            "The inbound service has been cancelled. "
            "Arrange alternative transport to the interchange."
        )
    elif rec_run_id is None:
        no_backup_msg = (
            "No suitable onward service in the available timetable."
        )
    else:
        no_backup_msg = None

    return EvalResult(
        freshness_state=freshness_state,
        age_minutes=age_min,
        widening_applied_minutes=widening,
        transfer_category=t_cat,
        transfer_min=t_min,
        transfer_max=t_max,
        ready_earliest=ready_l,
        ready_latest=ready_u,
        arrival_cutoff=cutoff,
        margin_minutes=margin,
        status=status,
        departure_basis=orig_basis,
        original_train_state=orig_state,
        recommended_run_id=rec_run_id,
        recommended_margin_minutes=rec_margin,
        recommended_is_next_day=rec_next_day,
        recommended_is_provisional=rec_provisional,
        no_backup_message=no_backup_msg,
    )

def evaluate_candidate(
    service,
    inbound_obs,
    onward_obs,
    evaluated_at,
    station_id,
    transfer_preference,
    bands_cfg,
):
    """Evaluate an individual onward service."""

    result = evaluate_trip(
        evaluated_at=evaluated_at,
        inbound_obs=inbound_obs,
        onward_services=[service],
        onward_obs_by_run={
            service["run_id"]: onward_obs
        } if onward_obs else {},
        original_run_id=service["run_id"],
        station_id=station_id,
        transfer_preference=transfer_preference,
        bands_cfg=bands_cfg,
    )

    return {
        "run_id": service["run_id"],
        "service_code": service["service_code"],
        "status": result.status,
        "freshness": result.freshness_state,
        "departure_basis": result.departure_basis,
        "train_state": result.original_train_state,
        "transfer_category": result.transfer_category,
        "transfer_min": result.transfer_min,
        "transfer_max": result.transfer_max,
        "ready_earliest": result.ready_earliest,
        "ready_latest": result.ready_latest,
        "arrival_cutoff": result.arrival_cutoff,
        "margin_minutes": result.margin_minutes,
        "feasible": (
            result.status == "on_track"
            and result.margin_minutes is not None
            and result.margin_minutes >= 0
            and result.original_train_state
            not in ("cancelled", "departed")
        ),
        "is_provisional": (
            result.status == "status_unavailable"
        ),
        "is_next_day": bool(
            service.get("is_next_day", False)
        ),
    }

def select_best_backup(
    evaluated_at,
    inbound_obs,
    onward_services,
    onward_obs_by_run,
    original_run_id,
    station_id,
    transfer_preference,
    bands_cfg,
):
    """Select the earliest conservatively feasible backup."""

    best_candidate = None
    best_departure = None

    stale_max_age = bands_cfg[
        "freshness_policy"
    ]["stale_max_age_minutes"]

    original_service = next(
        service
        for service in onward_services
        if service["run_id"] == original_run_id
    )

    for service in onward_services:

        run_id = service["run_id"]

        if run_id == original_run_id:
            continue
        if not is_matching_route(
            service,
            original_service,
            station_id,
        ):
            continue
        onward_obs = onward_obs_by_run.get(run_id)

        departure_low, _, basis, state, _ = (
            resolve_onward_departure(
                service,
                onward_obs,
                evaluated_at,
                stale_max_age,
            )
        )

        if state in ("cancelled", "departed"):
            continue

        if departure_low is None:
            continue

        if departure_low <= evaluated_at:
            continue

        candidate = evaluate_candidate(
            service,
            inbound_obs,
            onward_obs,
            evaluated_at,
            station_id,
            transfer_preference,
            bands_cfg,
        )

        if not candidate["feasible"]:
            continue

        candidate["departure"] = departure_low
        candidate["departure_basis"] = basis

        if (
            best_departure is None
            or departure_low < best_departure
        ):
            best_candidate = candidate
            best_departure = departure_low

    return best_candidate

def explain_backup_change(
    previous_candidate,
    reevaluated_candidate,
    new_candidate,
):
    """Explain why a previous backup is no longer feasible."""

    if previous_candidate is None:
        return None

    if reevaluated_candidate is None:
        return None

    if reevaluated_candidate["feasible"]:
        return None

    previous_margin = previous_candidate.get(
        "margin_minutes"
    )

    current_margin = reevaluated_candidate.get(
        "margin_minutes"
    )

    margin_lost = None

    if (
        previous_margin is not None
        and current_margin is not None
    ):
        margin_lost = (
            previous_margin - current_margin
        )

    old_ready = previous_candidate.get(
        "ready_latest"
    )

    new_ready = reevaluated_candidate.get(
        "ready_latest"
    )

    transfer_change = (
        reevaluated_candidate["transfer_max"]
        - previous_candidate["transfer_max"]
    )

    eta_change = None

    if old_ready is not None and new_ready is not None:
        ready_change = minutes_between(
            new_ready, old_ready
        )

        eta_change = ready_change - transfer_change

    reasons = []

    if reevaluated_candidate["train_state"] == "cancelled":
        reasons.append("The backup train was cancelled.")

    elif reevaluated_candidate["train_state"] == "departed":
        reasons.append("The backup train has departed.")

    else:
        if eta_change is not None and eta_change > 0:
            reasons.append(
                f"The latest ETA moved "
                f"{eta_change} min later."
            )

        if transfer_change > 0:
            reasons.append(
                f"The longest estimated transfer "
                f"increased by {transfer_change} min."
            )

        if current_margin is not None and current_margin < 0:
            reasons.append(
                f"The previous backup now falls "
                f"{abs(current_margin)} min short."
            )

    if not reasons:
        reasons.append(
            "The previous backup no longer "
            "clears the feasibility check."
        )

    return {
        "previous_run_id": previous_candidate["run_id"],
        "replacement_run_id": (
            new_candidate["run_id"]
            if new_candidate else None
        ),
        "previous_margin_minutes": previous_margin,
        "current_margin_minutes": current_margin,
        "margin_lost_minutes": margin_lost,
        "eta_change_minutes": eta_change,
        "transfer_change_minutes": transfer_change,
        "reason": " ".join(reasons),
    }
