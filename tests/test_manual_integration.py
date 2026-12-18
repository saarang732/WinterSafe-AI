from copy import deepcopy
from decimal import Decimal
import json

import pytest

from backend import app
from backend.replay import REPLAY
from backend.store import MemoryStore


INBOUND = "2026-12-20:WS-101"
ORIGINAL = "2026-12-20:WS-212"
BACKUP_1 = "2026-12-20:WS-218"
BACKUP_2 = "2026-12-20:WS-242"


@pytest.fixture(autouse=True)
def reset_store(monkeypatch):
    monkeypatch.setattr(
        app,
        "STORE",
        MemoryStore(),
    )


def create_manual(preference="standard"):

    payload = deepcopy(REPLAY["trip_input"])

    payload["mode"] = "manual"
    payload["transfer_preference"] = preference

    return app.create_trip(payload)


def observation(
    run_id=INBOUND,
    observed="17:35",
    earliest="17:48",
    latest="17:52",
    platform="2",
    state="estimated",
):

    def timestamp(value):
        return f"2026-12-20T{value}:00+05:30"

    bounds = None

    if earliest is not None:
        bounds = {
            "earliest": timestamp(earliest),
            "latest": timestamp(latest),
        }

    return {
        "run_id": run_id,
        "stop_id": "DEMO_JCT",
        "observed_at": timestamp(observed),
        "source": "manual_rider",
        "timing_bounds": bounds,
        "platform": platform,
        "train_state": state,
    }


def update(trip_id, payload):

    body, error = app.submit_update(
        trip_id,
        payload,
    )

    assert error is None, error

    return body


def test_manual_initially_unavailable():

    body = create_manual()
    decision = body["decision"]

    assert body["mode"] == "manual"

    assert decision["status"] == "status_unavailable"

    assert decision["inbound"]["eta_raw"] is None

    assert decision["original_service"][
        "margin_minutes"
    ] is None


def test_manual_first_observation():

    trip = create_manual()

    body = update(
        trip["trip_id"],
        observation(),
    )

    assert body["decision"]["status"] == "on_track"

    assert body["decision"]["original_service"][
        "margin_minutes"
    ] == 4


def test_manual_final_observation():

    trip = create_manual()

    body = update(
        trip["trip_id"],
        observation(
            observed="17:49",
            earliest="17:56",
            latest="18:02",
            platform="8",
        ),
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
        "run_id"
    ] == BACKUP_2


def test_manual_dynamic_withdrawal():

    trip = create_manual()
    trip_id = trip["trip_id"]

    update(trip_id, observation())

    body = update(
        trip_id,
        observation(
            observed="17:49",
            earliest="17:56",
            latest="18:02",
            platform="8",
        ),
    )

    withdrawn = body["decision"]["withdrawn_candidate"]

    assert withdrawn is not None

    assert withdrawn["run_id"] == BACKUP_1

    assert withdrawn["new_margin_minutes"] == -6

    assert withdrawn["transfer_change_minutes"] == 6


def test_manual_extra_time():

    trip = create_manual(preference="extra_time")

    body = update(
        trip["trip_id"],
        observation(),
    )

    assert body["transfer_preference"] == "extra_time"

    assert body["decision"]["status"] == "at_risk"

    assert body["decision"]["original_service"][
        "margin_minutes"
    ] == -1


def test_onward_update_preserves_inbound():

    trip = create_manual()
    trip_id = trip["trip_id"]

    update(trip_id, observation())

    body = update(
        trip_id,
        observation(
            run_id=ORIGINAL,
            observed="17:40",
            earliest="18:25",
            latest="18:25",
            platform="3",
        ),
    )

    decision = body["decision"]

    assert decision["inbound"]["run_id"] == INBOUND

    assert decision["inbound"]["platform"] == "2"

    assert decision["original_service"][
        "margin_minutes"
    ] == 17


def test_original_cancellation():

    trip = create_manual()
    trip_id = trip["trip_id"]

    update(trip_id, observation())

    body = update(
        trip_id,
        observation(
            run_id=ORIGINAL,
            observed="17:40",
            earliest=None,
            latest=None,
            platform="3",
            state="cancelled",
        ),
    )

    decision = body["decision"]

    assert decision["status"] == "likely_miss"

    assert decision["original_service"][
        "train_state"
    ] == "cancelled"

    assert decision["recommended_candidate"][
        "run_id"
    ] == BACKUP_1


def test_backup_cancellation():

    trip = create_manual()
    trip_id = trip["trip_id"]

    update(trip_id, observation())

    body = update(
        trip_id,
        observation(
            run_id=BACKUP_1,
            observed="17:40",
            earliest=None,
            latest=None,
            platform="3",
            state="cancelled",
        ),
    )

    assert body["decision"]["recommended_candidate"][
        "run_id"
    ] == BACKUP_2


def test_stale_inbound_recomputed():

    trip = create_manual()
    trip_id = trip["trip_id"]

    update(trip_id, observation())

    body = update(
        trip_id,
        observation(
            run_id=ORIGINAL,
            observed="17:46",
            earliest="18:12",
            latest="18:12",
            platform="3",
        ),
    )

    decision = body["decision"]

    assert decision["freshness"]["state"] == "stale"

    assert decision["freshness"][
        "widening_applied_minutes"
    ] == 8

    assert decision["status"] == "at_risk"


def test_invalid_run_rejected():

    trip = create_manual()

    body, error = app.submit_update(
        trip["trip_id"],
        observation(run_id="INVALID"),
    )

    assert body is None

    assert error["error"] == "invalid_observation"


def test_invalid_station_rejected():

    trip = create_manual()

    payload = observation()
    payload["stop_id"] = "INVALID"

    body, error = app.submit_update(
        trip["trip_id"],
        payload,
    )

    assert body is None

    assert error["error"] == "invalid_observation"


def test_duplicate_update_rejected():

    trip = create_manual()
    trip_id = trip["trip_id"]

    update(trip_id, observation())

    body, error = app.submit_update(
        trip_id,
        observation(),
    )

    assert body is None

    assert error["error"] == "stale_or_duplicate_observation"


def test_manual_clock_never_moves_backwards():

    trip = create_manual()
    trip_id = trip["trip_id"]

    update(
        trip_id,
        observation(
            observed="17:49",
            earliest="17:56",
            latest="18:02",
            platform="8",
        ),
    )

    body = update(
        trip_id,
        observation(
            run_id=ORIGINAL,
            observed="17:47",
            earliest="18:12",
            latest="18:12",
            platform="3",
        ),
    )

    assert body["decision"]["evaluated_at"] == (
        "2026-12-20T17:49:00+05:30"
    )


def test_manual_get_returns_latest_state():

    trip = create_manual()
    trip_id = trip["trip_id"]

    updated = update(
        trip_id,
        observation(
            observed="17:49",
            earliest="17:56",
            latest="18:02",
            platform="8",
        ),
    )

    response = app.handler(
        {
            "rawPath": f"/trips/{trip_id}",
            "requestContext": {
                "http": {
                    "method": "GET"
                }
            },
            "headers": {
                "authorization": (
                    "Bearer " + trip["trip_token"]
                )
            },
        },
        None,
    )

    assert response["statusCode"] == 200

    body = json.loads(response["body"])

    assert body["decision"] == updated["decision"]

    assert body["replay_state"] == updated["replay_state"]


def test_dynamodb_decimal_serialization():

    response = app._json_response(
        200,
        {
            "margin": Decimal("18"),
            "age": Decimal("1.5"),
        },
    )

    body = json.loads(response["body"])

    assert body["margin"] == 18

    assert body["age"] == 1.5

def test_inbound_cancellation_through_api():
    body = create_manual()
    trip_id = body["trip_id"]

    update(trip_id, observation())

    cancelled = observation(
        run_id=INBOUND,
        observed="17:40",
        earliest=None,
        latest=None,
        platform="2",
        state="cancelled",
    )

    body = update(trip_id, cancelled)
    decision = body["decision"]

    assert decision["status"] == "status_unavailable"
    assert decision["inbound"]["train_state"] == "cancelled"
    assert decision["recommended_candidate"] is None
    assert decision["ready_window"]["latest"] is None
    assert "cancelled" in decision["reason"].lower()


def test_inbound_cancellation_recovery():
    body = create_manual()
    trip_id = body["trip_id"]

    cancelled = observation(
        run_id=INBOUND,
        observed="17:40",
        earliest=None,
        latest=None,
        platform="2",
        state="cancelled",
    )

    update(trip_id, cancelled)

    recovered = observation(
        run_id=INBOUND,
        observed="17:41",
        earliest="17:48",
        latest="17:52",
        platform="2",
        state="estimated",
    )

    body = update(trip_id, recovered)
    decision = body["decision"]

    assert decision["status"] == "on_track"
    assert decision["original_service"]["margin_minutes"] == 4
    assert decision["recommended_candidate"] is not None

def test_manual_observation_with_seconds():
    body = create_manual()
    trip_id = body["trip_id"]

    payload = observation()

    payload["observed_at"] = (
        "2026-12-20T17:35:30+05:30"
    )

    payload["timing_bounds"]["earliest"] = (
        "2026-12-20T17:48:30+05:30"
    )

    payload["timing_bounds"]["latest"] = (
        "2026-12-20T17:52:30+05:30"
    )

    body = update(trip_id, payload)
    decision = body["decision"]

    assert decision["status"] == "on_track"

    assert (
        decision["original_service"]["margin_minutes"]
        == 3
    )

    assert decision["ready_window"]["latest"] == (
        "2026-12-20T18:08:30+05:30"
    )


def test_manual_precise_freshness_boundary():
    body = create_manual()
    trip_id = body["trip_id"]

    update(trip_id, observation())

    payload = observation(
        run_id=ORIGINAL,
        observed="17:45",
        earliest="18:12",
        latest="18:12",
        platform="3",
        state="estimated",
    )

    payload["observed_at"] = (
        "2026-12-20T17:45:01+05:30"
    )

    body = update(trip_id, payload)
    decision = body["decision"]

    assert decision["status"] == "at_risk"

    assert (
        decision["original_service"]["margin_minutes"]
        == -4
    )