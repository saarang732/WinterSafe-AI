from datetime import datetime

from backend.decision_builder import build_decision

from backend.replay import (
    TIMETABLE,
    REPLAY,
    replay_observations,
)

from backend.replay import (
    compute_replay_decision,
    latest_observations,
)


def test_computational_replay_statuses():

    previous = None

    statuses = []

    for index in range(4):

        decision = compute_replay_decision(
            index,
            previous,
        )

        statuses.append(decision["status"])

        previous = decision

    assert statuses == [
        "on_track",
        "at_risk",
        "at_risk",
        "likely_miss",
    ]


def test_computational_replay_margins():

    margins = []

    for index in range(4):

        decision = compute_replay_decision(
            index
        )

        margins.append(
            decision["original_service"][
                "margin_minutes"
            ]
        )

    assert margins == [4, -4, -4, -12]


def test_computational_replay_backups():

    backups = []

    for index in range(4):

        decision = compute_replay_decision(
            index
        )

        candidate = decision[
            "recommended_candidate"
        ]

        backups.append(
            candidate["service_code"]
            if candidate
            else None
        )

    assert backups == [
        "WS-218",
        "WS-218",
        "WS-218",
        "WS-242",
    ]


def test_latest_replay_observation():

    observations = replay_observations(3)

    latest = latest_observations(
        observations,
        "2026-12-20T17:49:00+05:30",
        "DEMO_JCT",
    )

    inbound = latest[
        "2026-12-20:WS-101"
    ]

    assert inbound["platform"] == "8"

    assert inbound["observation_id"] == (
        "obs_demo_02"
    )


def test_future_replay_observation_excluded():

    observations = replay_observations(3)

    latest = latest_observations(
        observations,
        "2026-12-20T17:47:00+05:30",
        "DEMO_JCT",
    )

    inbound = latest[
        "2026-12-20:WS-101"
    ]

    assert inbound["platform"] == "2"

    assert inbound["observation_id"] == (
        "obs_demo_01"
    )

def evaluate_checkpoint(index, previous=None):
    trip = REPLAY["trip_input"]

    checkpoint = REPLAY["checkpoints"][index]

    observations = replay_observations(index)

    latest_by_run = {}

    for obs in observations:
        run_id = obs["run_id"]

        if run_id not in latest_by_run:
            latest_by_run[run_id] = obs
            continue

        current_time = datetime.fromisoformat(
            obs["observed_at"]
        )

        previous_time = datetime.fromisoformat(
            latest_by_run[run_id]["observed_at"]
        )

        if current_time > previous_time:
            latest_by_run[run_id] = obs

    inbound_obs = latest_by_run.get(
        trip["inbound_run_id"]
    )

    onward_obs = {
        run_id: obs
        for run_id, obs in latest_by_run.items()
        if run_id != trip["inbound_run_id"]
    }

    inbound_service = next(
        service
        for service in TIMETABLE["inbound_services"]
        if service["run_id"] == trip["inbound_run_id"]
    )

    return build_decision(
        evaluated_at=datetime.fromisoformat(
            checkpoint["evaluated_at"]
        ),
        inbound_obs=inbound_obs,
        inbound_service=inbound_service,
        onward_services=TIMETABLE["onward_services"],
        onward_obs_by_run=onward_obs,
        original_run_id=trip["onward_run_id"],
        station_id=trip["interchange_station_id"],
        transfer_preference=trip["transfer_preference"],
        previous_decision=previous,
    )


def test_builder_initial_checkpoint():
    decision = evaluate_checkpoint(0)

    assert decision["status"] == "on_track"

    assert (
        decision["original_service"]["margin_minutes"]
        == 4
    )

    assert decision["recommended_candidate"] is not None

    assert (
        decision["recommended_candidate"]["service_code"]
        == "WS-218"
    )

    assert (
        decision["recommended_candidate"]["margin_minutes"]
        == 10
    )
    


def test_builder_stale_checkpoint():
    decision = evaluate_checkpoint(1)

    assert decision["status"] == "at_risk"

    assert (
        decision["freshness"]["widening_applied_minutes"]
        == 8
    )

    assert (
        decision["recommended_candidate"]["service_code"]
        == "WS-218"
    )

    assert (
        decision["recommended_candidate"]["margin_minutes"]
        == 2
    )


def test_builder_effective_eta():
    decision = evaluate_checkpoint(1)

    raw = decision["inbound"]["eta_raw"]

    effective = decision["inbound"]["eta_effective"]

    difference = (
        datetime.fromisoformat(effective["latest"])
        - datetime.fromisoformat(raw["latest"])
    )

    assert difference.total_seconds() == 480


def test_builder_second_risk_checkpoint():
    previous = evaluate_checkpoint(1)

    decision = evaluate_checkpoint(2, previous)

    assert decision["status"] == "at_risk"

    assert decision["withdrawn_candidate"] is None


def test_builder_final_checkpoint():
    previous = evaluate_checkpoint(2)

    decision = evaluate_checkpoint(3, previous)

    assert decision["status"] == "likely_miss"

    assert (
        decision["original_service"]["margin_minutes"]
        == -12
    )

    assert (
        decision["recommended_candidate"]["service_code"]
        == "WS-242"
    )

    assert (
        decision["recommended_candidate"]["margin_minutes"]
        == 18
    )


def test_builder_dynamic_withdrawal():
    previous = evaluate_checkpoint(2)

    decision = evaluate_checkpoint(3, previous)

    withdrawal = decision["withdrawn_candidate"]

    assert withdrawal is not None

    assert withdrawal["previous_margin_minutes"] == 2

    assert withdrawal["current_margin_minutes"] == -6

    assert withdrawal["margin_lost_minutes"] == 8

    assert withdrawal["eta_change_minutes"] == 2

    assert withdrawal["transfer_change_minutes"] == 6

def test_earliest_shortfall_initial():

    decision = compute_replay_decision(0)

    assert (
        decision["original_service"][
            "earliest_shortfall_minutes"
        ] == 0
    )


def test_earliest_shortfall_at_risk():

    decision = compute_replay_decision(1)

    assert (
        decision["original_service"][
            "earliest_shortfall_minutes"
        ] == 0
    )

    assert (
        decision["original_service"][
            "margin_minutes"
        ] == -4
    )


def test_earliest_shortfall_likely_miss():

    decision = compute_replay_decision(3)

    assert (
        decision["original_service"][
            "earliest_shortfall_minutes"
        ] == 2
    )

    assert (
        decision["original_service"][
            "margin_minutes"
        ] == -12
    )

def test_candidate_destination_arrival():

    decision = compute_replay_decision(3)

    candidate = decision["recommended_candidate"]

    assert candidate[
        "arrival_at_destination_scheduled"
    ] == "2026-12-20T19:55:00+05:30"


def test_withdrawal_frontend_contract():

    previous = compute_replay_decision(2)

    decision = compute_replay_decision(
        3, previous
    )

    withdrawn = decision["withdrawn_candidate"]

    assert withdrawn["run_id"] == (
        "2026-12-20:WS-218"
    )

    assert withdrawn["service_code"] == "WS-218"

    assert withdrawn["new_margin_minutes"] == -6

    assert withdrawn["previous_margin_minutes"] == 2

    assert withdrawn["margin_lost_minutes"] == 8


def test_extra_time_preview_initial():

    decision = compute_replay_decision(0)

    preview = decision["extra_time_preview"]

    assert preview[
        "transfer_band_min_minutes"
    ] == 17

    assert preview[
        "transfer_band_max_minutes"
    ] == 21

    assert preview["original_margin_minutes"] == -1

    assert preview["recommended_margin_minutes"] == 5

    assert preview["recommended_run_id"] == (
        "2026-12-20:WS-218"
    )


def test_extra_time_preview_stale():

    decision = compute_replay_decision(1)

    preview = decision["extra_time_preview"]

    assert preview["original_margin_minutes"] == -9

    assert preview["recommended_margin_minutes"] == 21

    assert preview["recommended_run_id"] == (
        "2026-12-20:WS-242"
    )


def test_extra_time_preview_final():

    decision = compute_replay_decision(3)

    preview = decision["extra_time_preview"]

    assert preview[
        "transfer_band_min_minutes"
    ] == 23

    assert preview[
        "transfer_band_max_minutes"
    ] == 27

    assert preview["original_margin_minutes"] == -17

    assert preview["recommended_margin_minutes"] == 13


def test_extra_time_preference_computed():

    from backend.replay import REPLAY

    trip = dict(REPLAY["trip_input"])

    trip["transfer_preference"] = "extra_time"

    decision = compute_replay_decision(
        0,
        trip_input=trip,
    )

    assert decision["status"] == "at_risk"

    assert decision["original_service"][
        "margin_minutes"
    ] == -1

    assert decision["extra_time_preview"] is None

    assert decision["transfer_band"][
        "extra_time_applied"
    ] is True


def test_builder_missing_observation():

    from backend.replay import TIMETABLE, REPLAY
    from backend.decision_builder import build_decision

    trip = REPLAY["trip_input"]

    decision = build_decision(
        evaluated_at="2026-12-20T17:35:00+05:30",
        inbound_obs=None,
        inbound_service=TIMETABLE["inbound_services"][0],
        onward_services=TIMETABLE["onward_services"],
        onward_obs_by_run={},
        original_run_id=trip["onward_run_id"],
        station_id=trip["interchange_station_id"],
        transfer_preference="standard",
    )

    assert decision["status"] == "status_unavailable"

    assert decision["inbound"]["train_state"] == "unavailable"

    assert decision["recommended_candidate"][
        "is_provisional"
    ] is True

    assert decision["recommended_candidate"][
        "margin_minutes"
    ] is None