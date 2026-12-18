import pytest

from scripts.benchmark_production import (
    run_production_benchmark,
    latest_observations,
)

from scripts.validate_fixtures import (
    load_json,
    parse_ist,
)


@pytest.fixture(scope="module")
def summary():

    return run_production_benchmark(
        load_json("transfer_bands.json"),
        load_json("benchmark_cases.json"),
    )


def test_benchmark_is_synthetic(summary):

    assert summary["is_synthetic"] is True


def test_benchmark_case_count(summary):

    assert summary["total_cases"] == 14

    assert summary["missed_or_cancelled_cases"] == 10

    assert summary["caught_cases"] == 4


def test_production_timely_warnings(summary):

    assert (
        summary["production_wintersafe"]["timely_warnings"]
        == 10
    )


def test_production_workable_backups(summary):

    assert (
        summary["production_wintersafe"]["workable_backups"]
        == 10
    )


def test_production_unnecessary_warnings(summary):

    assert (
        summary["production_wintersafe"]["unnecessary_warnings"]
        == 1
    )


def test_production_conservative_tradeoffs(summary):

    assert (
        summary["production_wintersafe"]["conservative_tradeoffs"]
        == 3
    )


def test_baseline_metrics(summary):

    baseline = summary["baseline_point_eta_10m"]

    assert baseline["timely_warnings"] == 2

    assert baseline["workable_backups"] == 6

    assert baseline["unnecessary_warnings"] == 0


def test_production_matches_reference_metrics(summary):

    assert (
        summary["production_wintersafe"]
        == summary["reference_wintersafe"]
    )


def test_production_matches_reference_checkpoints(summary):

    consistency = summary["reference_consistency"]

    assert consistency["mismatch_count"] == 0

    assert (
        consistency["matching_evaluations"]
        == summary["total_evaluations"]
    )


def test_every_case_has_checkpoint_results(summary):

    assert len(summary["rows"]) == 14

    for row in summary["rows"]:

        assert len(row["checkpoints"]) > 0


def test_canonical_demo_backup(summary):

    row = next(
        row for row in summary["rows"]
        if row["case_id"] == "bm_01_demo_canonical_shift"
    )

    assert row["final_status"] == "likely_miss"

    assert row["final_margin_minutes"] == -12

    assert (
        row["recommended_run_id"]
        == "2026-12-20:WS-242"
    )


def test_future_observations_excluded():

    benchmark = load_json("benchmark_cases.json")

    case = benchmark["cases"][0]

    active = latest_observations(
        case["observations"],
        parse_ist("2026-12-20T17:47:00+05:30"),
    )

    inbound = active["2026-12-20:WS-101"]

    assert inbound["platform"] == "2"

    assert inbound["observed_at"] == (
        "2026-12-20T17:35:00+05:30"
    )


def test_recovery_not_counted_as_final_false_alarm(summary):

    row = next(
        row for row in summary["rows"]
        if row["case_id"] == "bm_12_recovery_after_temporary_risk"
    )

    assert row["original_caught"] is True

    assert row["ever_warned"] is True

    assert row["final_status"] == "on_track"

    assert row["unnecessary_warning"] is False