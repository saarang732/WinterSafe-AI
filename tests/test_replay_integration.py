from copy import deepcopy
from unittest.mock import patch

from backend.replay import (
    REPLAY,
    replay_replacement,
    validate_trip_input,
)


def test_production_replay_initial():

    body, _ = replay_replacement(
        "trip_test",
        0,
    )

    decision = body["decision"]

    assert decision["status"] == "on_track"

    assert decision["original_service"][
        "margin_minutes"
    ] == 4

    assert decision["recommended_candidate"][
        "service_code"
    ] == "WS-218"


def test_production_replay_stale():

    body, _ = replay_replacement(
        "trip_test",
        1,
    )

    decision = body["decision"]

    assert decision["status"] == "at_risk"

    assert decision["freshness"][
        "widening_applied_minutes"
    ] == 8

    assert decision["recommended_candidate"][
        "margin_minutes"
    ] == 2


def test_production_replay_final():

    body, _ = replay_replacement(
        "trip_test",
        3,
    )

    decision = body["decision"]

    assert decision["status"] == "likely_miss"

    assert decision["original_service"][
        "margin_minutes"
    ] == -12

    assert decision["original_service"][
        "earliest_shortfall_minutes"
    ] == 2

    assert decision["recommended_candidate"][
        "service_code"
    ] == "WS-242"

    assert decision["recommended_candidate"][
        "margin_minutes"
    ] == 18


def test_direct_jump_preserves_withdrawal():

    body, _ = replay_replacement(
        "trip_test",
        3,
    )

    withdrawn = body["decision"][
        "withdrawn_candidate"
    ]

    assert withdrawn is not None

    assert withdrawn["service_code"] == "WS-218"

    assert withdrawn["new_margin_minutes"] == -6

    assert withdrawn["eta_change_minutes"] == 2

    assert withdrawn["transfer_change_minutes"] == 6


def test_replay_respects_extra_time():

    trip = deepcopy(REPLAY["trip_input"])

    trip["transfer_preference"] = "extra_time"

    body, _ = replay_replacement(
        "trip_test",
        0,
        trip_input=trip,
    )

    assert body["transfer_preference"] == "extra_time"

    assert body["decision"]["status"] == "at_risk"

    assert body["decision"]["original_service"][
        "margin_minutes"
    ] == -1


def test_replay_respects_operator_mode():

    trip = deepcopy(REPLAY["trip_input"])

    trip["mode"] = "operator_replay"

    body, _ = replay_replacement(
        "trip_test",
        2,
        trip_input=trip,
    )

    assert body["mode"] == "operator_replay"

    assert body["decision"]["latest_alert"] is not None


def test_replay_is_synthetic():

    body, _ = replay_replacement(
        "trip_test",
        0,
    )

    assert body["is_synthetic"] is True


def test_replay_uses_production_engine():

    from backend.replay import compute_replay_decision

    with patch(
        "backend.replay.compute_replay_decision",
        wraps=compute_replay_decision,
    ) as engine:

        replay_replacement(
            "trip_test",
            3,
        )

        assert engine.call_count == 4


def test_invalid_inbound_run_rejected():

    trip = deepcopy(REPLAY["trip_input"])

    trip["inbound_run_id"] = "invalid_train"

    valid, error = validate_trip_input(trip)

    assert valid is False

    assert error == "unsupported inbound_run_id"


def test_invalid_onward_run_rejected():

    trip = deepcopy(REPLAY["trip_input"])

    trip["onward_run_id"] = "invalid_train"

    valid, error = validate_trip_input(trip)

    assert valid is False

    assert error == "unsupported onward_run_id"