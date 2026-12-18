from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any


from .decision_engine import (
    evaluate_trip,
    evaluate_candidate,
    explain_backup_change,
    resolve_onward_departure,
    load_json,
)


BANDS = load_json("transfer_bands.json")

STATUS_LABELS = {
    "on_track": "On track",
    "at_risk": "At risk",
    "likely_miss": "Likely miss",
    "status_unavailable": "Status unavailable",
}


def iso(value):
    return value.isoformat() if value is not None else None


def parse_time(value):
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def window(earliest, latest):
    return {
        "earliest": iso(earliest),
        "latest": iso(latest),
    }


def effective_eta(result):
    """
    Recover the effective inbound ETA from the ready
    window by subtracting the transfer interval.
    """

    if (
        result.ready_earliest is None
        or result.ready_latest is None
        or result.transfer_min is None
        or result.transfer_max is None
    ):
        return None

    earliest = (
        result.ready_earliest
        - timedelta(minutes=result.transfer_min)
    )

    latest = (
        result.ready_latest
        - timedelta(minutes=result.transfer_max)
    )

    return window(earliest, latest)


def get_service(services, run_id):
    return next(
        (
            service
            for service in services
            if service["run_id"] == run_id
        ),
        None,
    )


def build_transfer_band(
    category,
    inbound_platform,
    onward_platform,
    transfer_min,
    transfer_max,
    preference,
):
    return {
        "category": category,
        "inbound_platform": inbound_platform,
        "onward_platform": onward_platform,
        "min_minutes": transfer_min,
        "max_minutes": transfer_max,
        "extra_time_applied": preference == "extra_time",
    }


def build_reason(result):
    if result.status == "status_unavailable":
        return (
            "The latest inbound observation is unavailable "
            "or too old for a reliable connection estimate."
        )

    if result.original_train_state == "cancelled":
        return "The original onward service has been cancelled."

    if result.original_train_state == "departed":
        return "The original onward service has departed."

    margin = result.margin_minutes

    if result.status == "on_track":
        return (
            f"The latest estimated ready time clears the "
            f"earliest departure by {margin} minutes."
        )

    if result.status == "at_risk":
        reason = (
            "The estimated ready window overlaps "
            "the original departure window."
        )

        if margin is not None:
            reason += (
                f" The conservative connection margin "
                f"is {margin:+d} minutes."
            )

        if result.widening_applied_minutes:
            reason += (
                f" The overdue observation widened the "
                f"latest ETA by "
                f"{result.widening_applied_minutes} minutes."
            )

        return reason

    return (
        "The original connection is unlikely to be "
        "reachable within the estimated transfer window."
    )


def build_next_action(result):
    if result.status == "on_track":
        return "Keep monitoring."

    if result.status == "status_unavailable":
        return (
            "Refresh the inbound observation before "
            "relying on a replacement service."
        )

    if result.recommended_run_id:
        return (
            "Review the recommended replacement "
            "and verify ticket availability."
        )

    return (
        "No suitable replacement is currently identified. "
        "Check alternative travel options."
    )


def compute_decision(
    evaluated_at,
    inbound_obs,
    onward_services,
    onward_obs_by_run,
    original_run_id,
    station_id,
    transfer_preference,
    bands_cfg=None,
):
    """
    Shared mathematical evaluation for manual updates,
    replay checkpoints and scheduled monitoring.
    """

    if bands_cfg is None:
        bands_cfg = BANDS

    evaluated_at = parse_time(evaluated_at)

    result = evaluate_trip(
        evaluated_at,
        inbound_obs,
        onward_services,
        onward_obs_by_run,
        original_run_id,
        station_id,
        transfer_preference,
        bands_cfg,
    )

    return result


def compute_withdrawal(
    previous_candidate,
    evaluated_at,
    inbound_obs,
    onward_services,
    onward_obs_by_run,
    replacement_run_id,
    station_id,
    transfer_preference,
    bands_cfg=None,
):
    """
    Re-evaluate a previously recommended service
    using the latest observations.
    """

    if not previous_candidate:
        return None

    if bands_cfg is None:
        bands_cfg = BANDS

    evaluated_at = parse_time(evaluated_at)

    previous_run_id = previous_candidate["run_id"]

    service = get_service(
        onward_services,
        previous_run_id,
    )

    if service is None:
        return None

    current = evaluate_candidate(
        service,
        inbound_obs,
        onward_obs_by_run.get(previous_run_id),
        evaluated_at,
        station_id,
        transfer_preference,
        bands_cfg,
    )

    if current["feasible"]:
        return None

    replacement = None

    if replacement_run_id:
        replacement_service = get_service(
            onward_services,
            replacement_run_id,
        )

        if replacement_service:
            replacement = evaluate_candidate(
                replacement_service,
                inbound_obs,
                onward_obs_by_run.get(
                    replacement_run_id
                ),
                evaluated_at,
                station_id,
                transfer_preference,
                bands_cfg,
            )


    previous = normalize_previous_candidate(
    previous_candidate
    )

    if (
        previous["transfer_max"] is None
        or current["transfer_max"] is None
    ):
        return None

    return explain_backup_change(
        previous,
        current,
        replacement,
)

def normalize_previous_candidate(candidate):
    """
    Convert an API candidate into the internal
    candidate representation used by the engine.
    """

    if not candidate:
        return None

    transfer_band = candidate.get(
        "transfer_band", {}
    )

    transfer_max = candidate.get(
        "transfer_max",
        transfer_band.get("max_minutes"),
    )

    margin = candidate.get("margin_minutes")

    ready_latest = candidate.get("ready_latest")

    if ready_latest is not None:
        ready_latest = parse_time(ready_latest)

    else:
        departure = candidate.get(
            "departure_window", {}
        ).get("earliest")

        if departure and margin is not None:
            ready_latest = (
                parse_time(departure)
                - timedelta(minutes=int(margin))
            )

    return {
        "run_id": candidate["run_id"],
        "margin_minutes": (
            int(margin)
            if margin is not None
            else None
        ),
        "transfer_max": (
            int(transfer_max)
            if transfer_max is not None
            else None
        ),
        "ready_latest": ready_latest,
    }

def build_service_details(
    service,
    observation,
    evaluated_at,
    bands_cfg,
):
    """
    Resolve the actual departure window and
    platform used for evaluating a service.
    """

    stale_max_age = int(
        bands_cfg["freshness_policy"]["stale_max_age_minutes"]
    )

    (
        departure_earliest,
        departure_latest,
        departure_basis,
        train_state,
        platform,
    ) = resolve_onward_departure(
        service,
        observation,
        evaluated_at,
        stale_max_age,
    )

    return {
        "run_id": service["run_id"],
        "service_code": service["service_code"],
        "departure_scheduled": (
            service["scheduled_departure"]
        ),
        "departure_window": window(
            departure_earliest,
            departure_latest,
        ),
        "departure_basis": departure_basis,
        "platform": platform,
        "train_state": train_state,
    }


def build_candidate_response(
    service,
    inbound_obs,
    onward_obs,
    evaluated_at,
    station_id,
    transfer_preference,
    bands_cfg,
    is_provisional=False,
):
    candidate = evaluate_candidate(
        service,
        inbound_obs,
        onward_obs,
        evaluated_at,
        station_id,
        transfer_preference,
        bands_cfg,
    )

    details = build_service_details(
        service,
        onward_obs,
        evaluated_at,
        bands_cfg,
    )

    inbound_platform = (
        inbound_obs.get("platform")
        if inbound_obs
        else None
    )

    details.update({
        "arrival_at_destination_scheduled": (
            service.get("scheduled_arrival")
        ),
        "transfer_band": build_transfer_band(
            candidate["transfer_category"],
            inbound_platform,
            details["platform"],
            candidate["transfer_min"],
            candidate["transfer_max"],
            transfer_preference,
        ),

        "arrival_cutoff": iso(
            candidate["arrival_cutoff"]
        ),

        "margin_minutes": (
            candidate["margin_minutes"]
        ),

        "is_next_day": bool(
            service.get("is_next_day", False)
        ),

        "is_provisional": is_provisional,

        "ticket_seat_status": "unverified",

        "selection_reason": (
            "Provisional service; refresh the "
            "inbound observation."
            if is_provisional
            else
            "Earliest remaining service clearing "
            "the estimated ready window."
        ),
    })

    return details

def compute_earliest_shortfall(
    ready_earliest,
    departure_latest,
):
    if (
        ready_earliest is None
        or departure_latest is None
    ):
        return None

    ready_earliest = parse_time(
        ready_earliest
    )

    departure_latest = parse_time(
        departure_latest
    )

    difference = (
        ready_earliest - departure_latest
    ).total_seconds() / 60

    return max(0, int(difference))

def build_extra_time_preview(
    evaluated_at,
    inbound_obs,
    onward_services,
    onward_obs_by_run,
    original_run_id,
    station_id,
    transfer_preference,
    bands_cfg,
):
    if transfer_preference == "extra_time":
        return None

    preview = compute_decision(
        evaluated_at=evaluated_at,
        inbound_obs=inbound_obs,
        onward_services=onward_services,
        onward_obs_by_run=onward_obs_by_run,
        original_run_id=original_run_id,
        station_id=station_id,
        transfer_preference="extra_time",
        bands_cfg=bands_cfg,
    )

    return {
        "transfer_band_min_minutes": (
            preview.transfer_min
        ),

        "transfer_band_max_minutes": (
            preview.transfer_max
        ),

        "original_arrival_cutoff": iso(
            preview.arrival_cutoff
        ),

        "original_margin_minutes": (
            preview.margin_minutes
        ),

        "recommended_run_id": (
            preview.recommended_run_id
        ),

        "recommended_margin_minutes": (
            preview.recommended_margin_minutes
        ),
    }

def build_decision(
    evaluated_at,
    inbound_obs,
    inbound_service,
    onward_services,
    onward_obs_by_run,
    original_run_id,
    station_id,
    transfer_preference,
    previous_decision=None,
    bands_cfg=None,
):
    if bands_cfg is None:
        bands_cfg = BANDS

    evaluated_at = parse_time(evaluated_at)

    result = compute_decision(
        evaluated_at,
        inbound_obs,
        onward_services,
        onward_obs_by_run,
        original_run_id,
        station_id,
        transfer_preference,
        bands_cfg,
    )

    original = get_service(
        onward_services,
        original_run_id,
    )

    original_details = build_service_details(
        original,
        onward_obs_by_run.get(original_run_id),
        evaluated_at,
        bands_cfg,
    )

    inbound_data = inbound_obs or {}

    inbound_platform = inbound_data.get("platform")

    original_details.update({
        "arrival_cutoff": iso(
            result.arrival_cutoff
        ),

        "margin_minutes": result.margin_minutes,

        "earliest_shortfall_minutes": compute_earliest_shortfall(
            result.ready_earliest,
            original_details["departure_window"]["latest"],
        ),
    })

    recommended = None

    if result.recommended_run_id:
        service = get_service(
            onward_services,
            result.recommended_run_id,
        )

        recommended = build_candidate_response(
            service,
            inbound_obs,
            onward_obs_by_run.get(
                result.recommended_run_id
            ),
            evaluated_at,
            station_id,
            transfer_preference,
            bands_cfg,
            result.recommended_is_provisional,
        )

    previous_candidate = None

    if previous_decision:
        previous_candidate = previous_decision.get(
            "recommended_candidate"
        )

    withdrawn = compute_withdrawal(
        previous_candidate,
        evaluated_at,
        inbound_obs,
        onward_services,
        onward_obs_by_run,
        recommended["run_id"]
        if recommended else None,
        station_id,
        transfer_preference,
        bands_cfg,
    )

    if withdrawn:
        withdrawn_service = get_service(
            onward_services,
            withdrawn["previous_run_id"],
        ) 

        withdrawn.update({
            "run_id": withdrawn["previous_run_id"],

            "service_code": (
                withdrawn_service["service_code"]
                if withdrawn_service else None
            ),

            "departure_scheduled": (
                withdrawn_service["scheduled_departure"]
                if withdrawn_service else None
            ),

            "new_margin_minutes": (
                withdrawn["current_margin_minutes"]
            ),
        })

    reason = build_reason(result)

    if inbound_data.get("train_state") == "cancelled":
        reason = (
            "The inbound service has been cancelled. "
            "The onward connection cannot be reliably evaluated."
        )

    if withdrawn:
        reason += " " + withdrawn["reason"]

    decision = {
        "evaluated_at": iso(evaluated_at),

        "status": result.status,

        "status_label": STATUS_LABELS[
            result.status
        ],

        "freshness": {
            "state": result.freshness_state,
            "age_minutes": result.age_minutes,
            "observed_at": inbound_data.get(
                "observed_at"
            ),
            "widening_applied_minutes": (
                result.widening_applied_minutes
            ),
            "source": inbound_data.get("source"),
        },

        "inbound": {
            "run_id": inbound_service["run_id"],
            "service_code": (
                inbound_service["service_code"]
            ),
            "train_state": inbound_data.get(
                "train_state", "unavailable"
            ),
            "platform": inbound_platform,
            "eta_raw": inbound_data.get(
                "timing_bounds"
            ),
            "eta_effective": effective_eta(
                result
            ),
        },

        "transfer_band": build_transfer_band(
            result.transfer_category,
            inbound_platform,
            original_details["platform"],
            result.transfer_min,
            result.transfer_max,
            transfer_preference,
        ),

        "ready_window": window(
            result.ready_earliest,
            result.ready_latest,
        ),

        "original_service": original_details,

        "recommended_candidate": recommended,

        "withdrawn_candidate": withdrawn,

        "extra_time_preview": build_extra_time_preview(
            evaluated_at,
            inbound_obs,
            onward_services,
            onward_obs_by_run,
            original_run_id,
            station_id,
            transfer_preference,
            bands_cfg,
        ),

        "no_backup_message": (
            result.no_backup_message
            if result.status != "on_track"
            else None
        ),

        "next_action": ( "Arrange alternative transport to the interchange." if inbound_data.get("train_state") == "cancelled" else build_next_action(result) ),

        "headline": (
            f"{STATUS_LABELS[result.status]} "
            f"for {original['service_code']}."
        ),

        "reason": reason,
    }

    return decision

