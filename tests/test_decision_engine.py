"""Automated tests for the WinterSafe decision engine."""

from copy import deepcopy
from datetime import timedelta

import pytest

from backend.decision_engine import (
    load_json,
    parse_ist,
    evaluate_trip,
    evaluate_candidate,
    select_best_backup,
    explain_backup_change,
    resolve_transfer_band,
)


TIMETABLE = load_json("timetable.json")
BANDS = load_json("transfer_bands.json")
REPLAY = load_json("demo_replay.json")

SERVICES = TIMETABLE["onward_services"]
OBSERVATIONS = REPLAY["observations"]
TRIP = REPLAY["trip_input"]

ORIGINAL = TRIP["onward_run_id"]
STATION = TRIP["interchange_station_id"]

BACKUP_1 = "2026-12-20:WS-218"
BACKUP_2 = "2026-12-20:WS-242"


def dt(time):
    return parse_ist(
        f"2026-12-20T{time}:00+05:30"
    )


def get_service(run_id):
    return next(
        service for service in SERVICES
        if service["run_id"] == run_id
    )


def evaluate(
    time,
    observation,
    services=None,
    onward_obs=None,
    preference="standard",
):
    return evaluate_trip(
        evaluated_at=dt(time),
        inbound_obs=observation,
        onward_services=(
            SERVICES if services is None
            else services
        ),
        onward_obs_by_run=onward_obs or {},
        original_run_id=ORIGINAL,
        station_id=STATION,
        transfer_preference=preference,
        bands_cfg=BANDS,
    )


def candidate(run_id, time, observation):
    return evaluate_candidate(
        service=get_service(run_id),
        inbound_obs=observation,
        onward_obs=None,
        evaluated_at=dt(time),
        station_id=STATION,
        transfer_preference="standard",
        bands_cfg=BANDS,
    )


# ---------------------------------------
# REPLAY TESTS
# ---------------------------------------

def test_frame_1_on_track():
    result = evaluate(
        "17:35", OBSERVATIONS[0]
    )

    assert result.status == "on_track"
    assert result.freshness_state == "fresh"
    assert result.margin_minutes == 4
    assert result.arrival_cutoff == dt("17:56")
    assert result.ready_earliest == dt("18:00")
    assert result.ready_latest == dt("18:08")


def test_frame_2_stale_observation():
    result = evaluate(
        "17:46", OBSERVATIONS[0]
    )

    assert result.status == "at_risk"
    assert result.freshness_state == "stale"
    assert result.widening_applied_minutes == 8
    assert result.margin_minutes == -4
    assert result.ready_latest == dt("18:16")
    assert result.recommended_run_id == BACKUP_1
    assert result.recommended_margin_minutes == 2


def test_frame_2_second_check():
    result = evaluate(
        "17:47", OBSERVATIONS[0]
    )

    assert result.status == "at_risk"
    assert result.margin_minutes == -4
    assert result.recommended_run_id == BACKUP_1


def test_frame_3_likely_miss():
    result = evaluate(
        "17:49", OBSERVATIONS[1]
    )

    assert result.status == "likely_miss"
    assert result.freshness_state == "fresh"
    assert result.transfer_min == 18
    assert result.transfer_max == 22
    assert result.margin_minutes == -12
    assert result.ready_earliest == dt("18:14")
    assert result.ready_latest == dt("18:24")
    assert result.recommended_run_id == BACKUP_2
    assert result.recommended_margin_minutes == 18


# ---------------------------------------
# FRESHNESS TESTS
# ---------------------------------------

def test_freshness_boundary():
    result = evaluate(
        "17:45", OBSERVATIONS[0]
    )

    assert result.freshness_state == "fresh"
    assert result.widening_applied_minutes == 0


def test_stale_boundary():
    result = evaluate(
        "18:00", OBSERVATIONS[0]
    )

    assert result.freshness_state == "stale"
    assert result.widening_applied_minutes == 8


def test_expired_observation():
    result = evaluate(
        "18:01", OBSERVATIONS[0]
    )

    assert result.freshness_state == "expired"
    assert result.status == "status_unavailable"
    assert result.margin_minutes is None


def test_missing_observation():
    result = evaluate("17:35", None)

    assert result.status == "status_unavailable"
    assert result.freshness_state == "unavailable"
    assert result.recommended_is_provisional


def test_no_cumulative_widening():
    observation = deepcopy(OBSERVATIONS[0])

    first = evaluate("17:46", observation)
    second = evaluate("17:47", observation)

    assert first.ready_latest == second.ready_latest
    assert first.widening_applied_minutes == 8
    assert second.widening_applied_minutes == 8
    assert observation == OBSERVATIONS[0]


def test_future_observation_rejected():
    with pytest.raises(ValueError):
        evaluate("17:34", OBSERVATIONS[0])


# ---------------------------------------
# TRANSFER TESTS
# ---------------------------------------

def test_same_platform():
    _, low, high = resolve_transfer_band(
        BANDS, STATION, "2", "2", "standard"
    )

    assert (low, high) == (6, 9)


def test_nearby_platform():
    _, low, high = resolve_transfer_band(
        BANDS, STATION, "2", "3", "standard"
    )

    assert (low, high) == (12, 16)


def test_long_crossing():
    _, low, high = resolve_transfer_band(
        BANDS, STATION, "8", "3", "standard"
    )

    assert (low, high) == (18, 22)


def test_unknown_platform():
    _, low, high = resolve_transfer_band(
        BANDS, STATION, None, "3", "standard"
    )

    assert (low, high) == (16, 24)


def test_extra_transfer_time():
    _, low, high = resolve_transfer_band(
        BANDS, STATION, "2", "3", "extra_time"
    )

    assert (low, high) == (17, 21)


# ---------------------------------------
# BACKUP TESTS
# ---------------------------------------

def test_first_backup_feasible():
    result = candidate(
        BACKUP_1, "17:46", OBSERVATIONS[0]
    )

    assert result["feasible"]
    assert result["margin_minutes"] == 2


def test_first_backup_becomes_infeasible():
    result = candidate(
        BACKUP_1, "17:49", OBSERVATIONS[1]
    )

    assert not result["feasible"]
    assert result["margin_minutes"] == -6


def test_second_backup_feasible():
    result = candidate(
        BACKUP_2, "17:49", OBSERVATIONS[1]
    )

    assert result["feasible"]
    assert result["margin_minutes"] == 18


def test_unsorted_timetable():
    result = evaluate(
        "17:46",
        OBSERVATIONS[0],
        services=list(reversed(SERVICES)),
    )

    assert result.recommended_run_id == BACKUP_1
    assert result.recommended_margin_minutes == 2


def test_no_available_backup():
    result = evaluate(
        "17:49",
        OBSERVATIONS[1],
        services=[get_service(ORIGINAL)],
    )

    assert result.recommended_run_id is None
    assert result.no_backup_message is not None


def test_select_best_backup():
    result = select_best_backup(
        evaluated_at=dt("17:46"),
        inbound_obs=OBSERVATIONS[0],
        onward_services=list(reversed(SERVICES)),
        onward_obs_by_run={},
        original_run_id=ORIGINAL,
        station_id=STATION,
        transfer_preference="standard",
        bands_cfg=BANDS,
    )

    assert result is not None
    assert result["run_id"] == BACKUP_1
    assert result["margin_minutes"] == 2


# ---------------------------------------
# WITHDRAWAL AND EXPLANATION TESTS
# ---------------------------------------

def test_backup_withdrawal():
    previous = candidate(
        BACKUP_1, "17:46", OBSERVATIONS[0]
    )

    reevaluated = candidate(
        BACKUP_1, "17:49", OBSERVATIONS[1]
    )

    replacement = candidate(
        BACKUP_2, "17:49", OBSERVATIONS[1]
    )

    explanation = explain_backup_change(
        previous,
        reevaluated,
        replacement,
    )

    assert explanation is not None

    assert (
        explanation["previous_run_id"]
        == BACKUP_1
    )

    assert (
        explanation["replacement_run_id"]
        == BACKUP_2
    )

    assert explanation["previous_margin_minutes"] == 2
    assert explanation["current_margin_minutes"] == -6
    assert explanation["margin_lost_minutes"] == 8
    assert explanation["eta_change_minutes"] == 2
    assert explanation["transfer_change_minutes"] == 6


def test_no_unnecessary_withdrawal():
    previous = candidate(
        BACKUP_1, "17:46", OBSERVATIONS[0]
    )

    current = candidate(
        BACKUP_1, "17:47", OBSERVATIONS[0]
    )

    assert explain_backup_change(
        previous, current, current
    ) is None


def test_no_previous_backup():
    assert explain_backup_change(
        None, None, None
    ) is None

# ---------------------------------------
# CANCELLATION AND DEPARTURE TESTS
# ---------------------------------------

def test_departed_candidate_excluded():
    result = candidate(
        BACKUP_1, "18:19", OBSERVATIONS[1]
    )

    assert not result["feasible"]


def test_original_departure_passed():
    result = evaluate(
        "18:13", OBSERVATIONS[1]
    )

    assert result.status == "likely_miss"


def test_actual_arrival():
    observation = deepcopy(OBSERVATIONS[0])

    observation["train_state"] = "arrived"

    observation["timing_bounds"] = {
        "earliest": dt("17:50").isoformat(),
        "latest": dt("17:50").isoformat(),
    }

    observation["observed_at"] = (
        dt("17:50").isoformat()
    )

    result = evaluate("17:51", observation)

    assert result.ready_earliest == dt("18:02")
    assert result.ready_latest == dt("18:06")
    assert result.margin_minutes == 6
    assert result.status == "on_track"


def test_provisional_backup_unsorted_timetable():
    result = evaluate(
        "17:35",
        None,
        services=list(reversed(SERVICES)),
    )

    assert result.status == "status_unavailable"
    assert result.recommended_is_provisional
    assert result.recommended_run_id == BACKUP_1


def test_backup_exact_zero_margin():
    observation = deepcopy(OBSERVATIONS[0])

    observation["timing_bounds"]["latest"] = (
        dt("18:02").isoformat()
    )

    result = candidate(
        BACKUP_1, "17:35", observation
    )

    assert result["margin_minutes"] == 0
    assert result["feasible"]


def test_withdrawal_without_replacement():
    previous = candidate(
        BACKUP_1, "17:46", OBSERVATIONS[0]
    )

    current = candidate(
        BACKUP_1, "17:49", OBSERVATIONS[1]
    )

    explanation = explain_backup_change(
        previous,
        current,
        None,
    )

    assert explanation is not None
    assert explanation["replacement_run_id"] is None
    assert explanation["margin_lost_minutes"] == 8


def test_candidate_evaluation_is_deterministic():
    first = candidate(
        BACKUP_1, "17:46", OBSERVATIONS[0]
    )

    second = candidate(
        BACKUP_1, "17:46", OBSERVATIONS[0]
    )

    assert first == second