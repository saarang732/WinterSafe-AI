from copy import deepcopy
from datetime import datetime, timedelta

import pytest

from backend.decision_engine import (
    evaluate_trip,
    minutes_between,
    resolve_onward_departure,
    load_json,
)

from backend.replay import (
    REPLAY,
    TIMETABLE,
    replay_observations,
)


BANDS = load_json("transfer_bands.json")
TRIP = REPLAY["trip_input"]

INBOUND = TRIP["inbound_run_id"]
ORIGINAL = TRIP["onward_run_id"]

BACKUP_1 = "2026-12-20:WS-218"
BACKUP_2 = "2026-12-20:WS-242"

STATION = TRIP["interchange_station_id"]


def timestamp(value):
    return datetime.fromisoformat(
        f"2026-12-20T{value}+05:30"
    )


def inbound_observation():
    return deepcopy(
        next(
            obs
            for obs in replay_observations(0)
            if obs["run_id"] == INBOUND
        )
    )


def onward_service(run_id):
    return deepcopy(
        next(
            service
            for service in TIMETABLE["onward_services"]
            if service["run_id"] == run_id
        )
    )


def evaluate(
    evaluated_at,
    inbound=None,
    onward_observations=None,
    services=None,
):
    return evaluate_trip(
        evaluated_at=evaluated_at,
        inbound_obs=inbound,
        onward_services=(
            deepcopy(TIMETABLE["onward_services"])
            if services is None
            else services
        ),
        onward_obs_by_run=onward_observations or {},
        original_run_id=ORIGINAL,
        station_id=STATION,
        transfer_preference="standard",
        bands_cfg=BANDS,
    )


# ------------------------------------------
# Timestamp precision
# ------------------------------------------

def test_positive_fractional_minute():
    start = timestamp("17:35:00")
    end = start + timedelta(seconds=270)

    assert minutes_between(end, start) == 4


def test_negative_fractional_minute():
    start = timestamp("17:35:00")
    end = start - timedelta(seconds=30)

    assert minutes_between(end, start) == -1


def test_negative_four_and_half_minutes():
    start = timestamp("17:35:00")
    end = start - timedelta(seconds=270)

    assert minutes_between(end, start) == -5


def test_positive_subminute_margin():
    start = timestamp("17:35:00")
    end = start + timedelta(seconds=30)

    assert minutes_between(end, start) == 0


# ------------------------------------------
# Precise freshness boundaries
# ------------------------------------------

def test_exact_ten_minutes_is_fresh():
    result = evaluate(
        timestamp("17:45:00"),
        inbound_observation(),
    )

    assert result.freshness_state == "fresh"
    assert result.age_minutes == 10
    assert result.widening_applied_minutes == 0


def test_ten_minutes_one_second_is_stale():
    result = evaluate(
        timestamp("17:45:01"),
        inbound_observation(),
    )

    assert result.freshness_state == "stale"
    assert result.age_minutes == 10
    assert result.widening_applied_minutes == 8


def test_exact_twenty_five_minutes_is_stale():
    result = evaluate(
        timestamp("18:00:00"),
        inbound_observation(),
    )

    assert result.freshness_state == "stale"
    assert result.age_minutes == 25


def test_twenty_five_minutes_one_second_is_expired():
    result = evaluate(
        timestamp("18:00:01"),
        inbound_observation(),
    )

    assert result.freshness_state == "expired"
    assert result.age_minutes == 25
    assert result.ready_latest is None


# ------------------------------------------
# Inbound cancellation
# ------------------------------------------

def test_cancelled_inbound_does_not_crash():
    inbound = inbound_observation()

    inbound["train_state"] = "cancelled"
    inbound["timing_bounds"] = None

    result = evaluate(
        timestamp("17:40:00"),
        inbound,
    )

    assert result.status == "status_unavailable"
    assert result.ready_earliest is None
    assert result.ready_latest is None


def test_cancelled_inbound_has_no_backup():
    inbound = inbound_observation()

    inbound["train_state"] = "cancelled"
    inbound["timing_bounds"] = None

    result = evaluate(
        timestamp("17:40:00"),
        inbound,
    )

    assert result.recommended_run_id is None
    assert result.recommended_margin_minutes is None
    assert result.no_backup_message is not None


# ------------------------------------------
# Future-dated onward observations
# ------------------------------------------

def test_future_cancellation_is_ignored():
    service = onward_service(ORIGINAL)

    observation = {
        "run_id": ORIGINAL,
        "stop_id": STATION,
        "observed_at": timestamp(
            "17:50:00"
        ).isoformat(),
        "source": "manual_rider",
        "train_state": "cancelled",
        "timing_bounds": None,
        "platform": "3",
    }

    dep_l, dep_u, basis, state, platform = (
        resolve_onward_departure(
            service,
            observation,
            timestamp("17:40:00"),
            25,
        )
    )

    assert basis == "scheduled_assumption"
    assert state == "estimated"
    assert dep_l == timestamp("18:12:00")
    assert dep_u == timestamp("18:12:00")


def test_future_delay_is_ignored():
    service = onward_service(ORIGINAL)

    observation = {
        "run_id": ORIGINAL,
        "stop_id": STATION,
        "observed_at": timestamp(
            "17:50:00"
        ).isoformat(),
        "source": "manual_rider",
        "train_state": "estimated",
        "timing_bounds": {
            "earliest": timestamp(
                "18:40:00"
            ).isoformat(),
            "latest": timestamp(
                "18:45:00"
            ).isoformat(),
        },
        "platform": "3",
    }

    dep_l, dep_u, basis, state, platform = (
        resolve_onward_departure(
            service,
            observation,
            timestamp("17:40:00"),
            25,
        )
    )

    assert basis == "scheduled_assumption"
    assert dep_l == timestamp("18:12:00")
    assert dep_u == timestamp("18:12:00")


# ------------------------------------------
# Route compatibility
# ------------------------------------------

def test_wrong_destination_backup_excluded():
    services = deepcopy(
        TIMETABLE["onward_services"]
    )

    for service in services:
        if service["run_id"] == BACKUP_1:
            service["destination_station_id"] = (
                "WRONG_DESTINATION"
            )

    result = evaluate(
        timestamp("17:35:00"),
        inbound_observation(),
        services=services,
    )

    assert result.recommended_run_id == BACKUP_2


def test_wrong_origin_backup_excluded():
    services = deepcopy(
        TIMETABLE["onward_services"]
    )

    for service in services:
        if service["run_id"] == BACKUP_1:
            service["origin_station_id"] = (
                "WRONG_STATION"
            )

    result = evaluate(
        timestamp("17:35:00"),
        inbound_observation(),
        services=services,
    )

    assert result.recommended_run_id == BACKUP_2


def test_no_matching_backup_available():
    services = deepcopy(
        TIMETABLE["onward_services"]
    )

    for service in services:
        if service["run_id"] != ORIGINAL:
            service["destination_station_id"] = (
                "WRONG_DESTINATION"
            )

    result = evaluate(
        timestamp("17:35:00"),
        inbound_observation(),
        services=services,
    )

    assert result.recommended_run_id is None