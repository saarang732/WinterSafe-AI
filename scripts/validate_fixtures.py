#!/usr/bin/env python3
"""Validate WinterSafe AI v1 fixtures, cross-check interval math, and run the synthetic benchmark.

This script uses only the Python standard library so any teammate can run it immediately.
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


def minutes_between(later: datetime, earlier: datetime) -> int:
    """Return exact integer minutes between two datetimes (raises if non-integral)."""
    seconds = (later - earlier).total_seconds()
    if seconds % 60 != 0:
        raise ValueError(f"Non-minute delta {seconds}s between {earlier} and {later}")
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
        obs_age = minutes_between(evaluated_at, obs_at)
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


def evaluate_reference(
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
    if inbound_obs is None or inbound_obs["train_state"] == "unavailable":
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
        age_min = minutes_between(evaluated_at, obs_at)
        if age_min < 0:
            raise ValueError(f"Observation {obs_at} is in the future vs {evaluated_at}")
        raw_l = parse_ist(inbound_obs["timing_bounds"]["earliest"])
        raw_u = parse_ist(inbound_obs["timing_bounds"]["latest"])
        is_actual_arrival = False
        if age_min <= fresh_max:
            freshness_state = "fresh"
            widening = 0
            eta_l, eta_u = raw_l, raw_u
        elif age_min <= stale_max:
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
    rec_run_id: str | None = None
    rec_margin: int | None = None
    rec_next_day = False
    rec_provisional = False

    for cand in onward_services:
        if cand["run_id"] == original_run_id:
            continue
        dep_l, dep_u, _, c_state, c_plat = resolve_onward_departure(
            cand, onward_obs_by_run.get(cand["run_id"]), evaluated_at, stale_max
        )
        if c_state in ("cancelled", "departed") or dep_l is None or dep_l <= evaluated_at:
            continue

        if status == "status_unavailable":
            rec_run_id = cand["run_id"]
            rec_margin = None
            rec_next_day = bool(cand.get("is_next_day", False))
            rec_provisional = True
            break

        _, ct_min, ct_max = resolve_transfer_band(
            bands_cfg, station_id, in_plat, c_plat, transfer_preference
        )
        assert eta_u is not None
        cand_ready_u = eta_u + timedelta(minutes=ct_max)
        if dep_l >= cand_ready_u:
            rec_run_id = cand["run_id"]
            rec_margin = minutes_between(dep_l, cand_ready_u)
            rec_next_day = bool(cand.get("is_next_day", False))
            rec_provisional = False
            break

    no_backup_msg = (
        "No suitable onward service in the available timetable."
        if rec_run_id is None
        else None
    )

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


def validate_demo_replay(
    timetable: dict[str, Any],
    bands: dict[str, Any],
    replay: dict[str, Any],
    expected: dict[str, Any],
    mocks: dict[str, Any],
) -> None:
    """Validate demo_replay.json, expected_outcomes.json, and mock_api_responses.json."""
    obs_by_id = {obs["observation_id"]: obs for obs in replay["observations"]}
    # Verify monotonic observation timestamps
    last_obs_at: dict[tuple[str, str], datetime] = {}
    for obs in replay["observations"]:
        key = (obs["run_id"], obs["stop_id"])
        obs_dt = parse_ist(obs["observed_at"])
        if key in last_obs_at and obs_dt <= last_obs_at[key]:
            raise AssertionError(f"Non-increasing observation time in replay: {obs['observation_id']}")
        last_obs_at[key] = obs_dt

    assert len(replay["checkpoints"]) == len(expected["checkpoints"]) == 4

    for cp, exp_cp in zip(replay["checkpoints"], expected["checkpoints"]):
        assert cp["step_index"] == exp_cp["step_index"]
        assert cp["step_id"] == exp_cp["step_id"]
        eval_at = parse_ist(cp["evaluated_at"])
        active_obs = [obs_by_id[oid] for oid in cp["active_observation_ids"]]
        inbound_obs = max(
            (o for o in active_obs if o["run_id"] == replay["trip_input"]["inbound_run_id"]),
            key=lambda o: parse_ist(o["observed_at"]),
        )
        res = evaluate_reference(
            evaluated_at=eval_at,
            inbound_obs=inbound_obs,
            onward_services=timetable["onward_services"],
            onward_obs_by_run={},
            original_run_id=replay["trip_input"]["onward_run_id"],
            station_id=replay["trip_input"]["interchange_station_id"],
            transfer_preference=replay["trip_input"]["transfer_preference"],
            bands_cfg=bands,
        )
        dec = exp_cp["decision"]
        assert res.freshness_state == dec["freshness"]["state"], cp["step_id"]
        assert res.age_minutes == dec["freshness"]["age_minutes"], cp["step_id"]
        assert res.widening_applied_minutes == dec["freshness"]["widening_applied_minutes"], cp["step_id"]
        assert res.transfer_min == dec["transfer_band"]["min_minutes"], cp["step_id"]
        assert res.transfer_max == dec["transfer_band"]["max_minutes"], cp["step_id"]
        assert res.ready_earliest == parse_ist(dec["ready_window"]["earliest"]), cp["step_id"]
        assert res.ready_latest == parse_ist(dec["ready_window"]["latest"]), cp["step_id"]
        assert res.arrival_cutoff == parse_ist(dec["original_service"]["arrival_cutoff"]), cp["step_id"]
        assert res.margin_minutes == dec["original_service"]["margin_minutes"], cp["step_id"]
        assert res.status == dec["status"], cp["step_id"]
        assert res.recommended_run_id == dec["recommended_candidate"]["run_id"], cp["step_id"]
        assert res.recommended_margin_minutes == dec["recommended_candidate"]["margin_minutes"], cp["step_id"]

    # Cross-check mock_api_responses step metadata and inlined decisions
    assert len(mocks["get_trip_responses_by_step"]) == 4
    assert mocks["post_trips_response_201"]["decision"] == expected["checkpoints"][0]["decision"]
    for i, mock_step in enumerate(mocks["get_trip_responses_by_step"]):
        assert mock_step["body"]["replay_state"]["step_id"] == expected["checkpoints"][i]["step_id"]
        assert mock_step["body"]["replay_state"]["synthetic_clock"] == expected["checkpoints"][i]["evaluated_at"]
        assert mock_step["body"]["decision"] == expected["checkpoints"][i]["decision"], f"mock step {i} mismatch"


def validate_edge_cases(timetable: dict[str, Any], bands: dict[str, Any], edge_cases: dict[str, Any]) -> None:
    """Verify all Section 7 edge cases against the reference interval evaluator."""
    for case in edge_cases["cases"]:
        cid = case["case_id"]
        if cid == "ec_11_duplicate_or_older_observation":
            existing_dt = parse_ist(case["existing_observation"]["observed_at"])
            for cand in case["candidate_observations"]:
                cand_dt = parse_ist(cand["observed_at"])
                accepted = cand_dt > existing_dt
                assert accepted == cand["expected_accepted"], f"{cid}: {cand}"
            continue

        eval_at = parse_ist(case["evaluated_at"])
        onward_services = case.get("custom_onward_services", timetable["onward_services"])
        original_run_id = case.get("original_onward_run_id", "2026-12-20:WS-212")
        onward_obs_by_run = {o["run_id"]: o for o in case.get("onward_observations", [])}

        res = evaluate_reference(
            evaluated_at=eval_at,
            inbound_obs=case["inbound_observation"],
            onward_services=onward_services,
            onward_obs_by_run=onward_obs_by_run,
            original_run_id=original_run_id,
            station_id="DEMO_JCT",
            transfer_preference=case["transfer_preference"],
            bands_cfg=bands,
        )
        exp = case["expected"]
        assert res.freshness_state == exp["freshness_state"], f"{cid}: freshness {res.freshness_state}"
        assert res.age_minutes == exp["age_minutes"], f"{cid}: age {res.age_minutes}"
        assert res.widening_applied_minutes == exp["widening_applied_minutes"], f"{cid}: widening"
        assert res.transfer_min == exp["transfer_band_min"], f"{cid}: transfer_min"
        assert res.transfer_max == exp["transfer_band_max"], f"{cid}: transfer_max"
        assert (
            (res.ready_earliest is None and exp["ready_earliest"] is None)
            or res.ready_earliest == parse_ist(exp["ready_earliest"])
        ), f"{cid}: ready_earliest"
        assert (
            (res.ready_latest is None and exp["ready_latest"] is None)
            or res.ready_latest == parse_ist(exp["ready_latest"])
        ), f"{cid}: ready_latest"
        assert (
            (res.arrival_cutoff is None and exp["arrival_cutoff"] is None)
            or res.arrival_cutoff == parse_ist(exp["arrival_cutoff"])
        ), f"{cid}: arrival_cutoff"
        assert res.margin_minutes == exp["margin_minutes"], f"{cid}: margin {res.margin_minutes}"
        assert res.status == exp["status"], f"{cid}: status {res.status}"
        assert res.recommended_run_id == exp["recommended_run_id"], f"{cid}: rec {res.recommended_run_id}"
        if "recommended_margin_minutes" in exp:
            assert res.recommended_margin_minutes == exp["recommended_margin_minutes"], f"{cid}: rec_margin"
        if "recommended_is_next_day" in exp:
            assert res.recommended_is_next_day == exp["recommended_is_next_day"], f"{cid}: is_next_day"
        if "recommended_is_provisional" in exp:
            assert res.recommended_is_provisional == exp["recommended_is_provisional"], f"{cid}: is_provisional"
        if "departure_basis" in exp:
            assert res.departure_basis == exp["departure_basis"], f"{cid}: dep_basis"
        if "original_train_state" in exp:
            assert res.original_train_state == exp["original_train_state"], f"{cid}: orig_state"
        if "no_backup_message" in exp:
            assert res.no_backup_message == exp["no_backup_message"], f"{cid}: no_backup_message"


def run_benchmark(bands: dict[str, Any], benchmark: dict[str, Any]) -> dict[str, Any]:
    """Compare WinterSafe against the 10-min point-ETA baseline across all benchmark cases."""
    onward_services = benchmark["extended_corridor_onward_services"]
    original_run_id = "2026-12-20:WS-212"

    ws_metrics = {"timely_warnings": 0, "unnecessary_warnings": 0, "workable_backups": 0, "conservative_tradeoffs": 0}
    bl_metrics = {"timely_warnings": 0, "unnecessary_warnings": 0, "workable_backups": 0, "conservative_tradeoffs": 0}
    missed_cases = 0
    caught_cases = 0
    rows: list[dict[str, Any]] = []

    for case in benchmark["cases"]:
        actuals = case["scripted_actuals"]
        actual_arrival = parse_ist(actuals["actual_inbound_arrival"])
        actual_ready = actual_arrival + timedelta(minutes=int(actuals["actual_walk_and_board_minutes"]))
        actual_deps = actuals["actual_onward_departures"]

        orig_actual = actual_deps[original_run_id]
        actual_original_caught = orig_actual != "cancelled" and actual_ready <= parse_ist(orig_actual)
        if actual_original_caught:
            caught_cases += 1
        else:
            missed_cases += 1

        catchable_backups = [
            s["run_id"]
            for s in onward_services
            if s["run_id"] != original_run_id
            and actual_deps[s["run_id"]] != "cancelled"
            and actual_ready <= parse_ist(actual_deps[s["run_id"]])
        ]
        earliest_catchable = catchable_backups[0] if catchable_backups else None

        # Simulate cadence checks for WinterSafe and Point-ETA baseline
        ws_warn_time: datetime | None = None
        bl_warn_time: datetime | None = None
        ws_last_res: EvalResult | None = None
        bl_last_rec: str | None = None

        for t_str in case["cadence_times"]:
            eval_at = parse_ist(t_str)
            active = [o for o in case["observations"] if parse_ist(o["observed_at"]) <= eval_at]
            in_obs = max(
                (o for o in active if o["run_id"] == "2026-12-20:WS-101"),
                key=lambda o: parse_ist(o["observed_at"]),
                default=None,
            )
            onward_obs_by_run: dict[str, dict[str, Any]] = {}
            for o in active:
                if o["run_id"] != "2026-12-20:WS-101":
                    prev = onward_obs_by_run.get(o["run_id"])
                    if prev is None or parse_ist(o["observed_at"]) > parse_ist(prev["observed_at"]):
                        onward_obs_by_run[o["run_id"]] = o

            # WinterSafe decision
            ws_res = evaluate_reference(
                evaluated_at=eval_at,
                inbound_obs=in_obs,
                onward_services=onward_services,
                onward_obs_by_run=onward_obs_by_run,
                original_run_id=original_run_id,
                station_id="DEMO_JCT",
                transfer_preference=case["transfer_preference"],
                bands_cfg=bands,
            )
            ws_last_res = ws_res
            if ws_res.status in ("at_risk", "likely_miss") and ws_warn_time is None:
                ws_warn_time = eval_at

            # Point-ETA fixed 10m baseline
            if in_obs is not None and in_obs.get("timing_bounds"):
                b_l = parse_ist(in_obs["timing_bounds"]["earliest"])
                b_u = parse_ist(in_obs["timing_bounds"]["latest"])
                midpoint_eta = b_l + (b_u - b_l) / 2
                bl_ready = midpoint_eta + timedelta(minutes=10)
            else:
                bl_ready = eval_at + timedelta(minutes=10)

            orig_svc = next(s for s in onward_services if s["run_id"] == original_run_id)
            orig_obs = onward_obs_by_run.get(original_run_id)
            if orig_obs and orig_obs["train_state"] == "cancelled":
                bl_misses_orig = True
            elif orig_obs and orig_obs.get("timing_bounds"):
                bl_misses_orig = bl_ready > parse_ist(orig_obs["timing_bounds"]["earliest"])
            else:
                bl_misses_orig = bl_ready > parse_ist(orig_svc["scheduled_departure"])

            if bl_misses_orig and bl_warn_time is None:
                bl_warn_time = eval_at

            bl_rec = None
            for cand in onward_services:
                if cand["run_id"] == original_run_id:
                    continue
                c_obs = onward_obs_by_run.get(cand["run_id"])
                if c_obs and c_obs["train_state"] == "cancelled":
                    continue
                c_dep = (
                    parse_ist(c_obs["timing_bounds"]["earliest"])
                    if c_obs and c_obs.get("timing_bounds")
                    else parse_ist(cand["scheduled_departure"])
                )
                if c_dep > eval_at and c_dep >= bl_ready:
                    bl_rec = cand["run_id"]
                    break
            bl_last_rec = bl_rec

        assert ws_last_res is not None
        ws_final_warn = ws_last_res.status in ("at_risk", "likely_miss")
        bl_final_warn = bl_warn_time is not None

        if not actual_original_caught:
            if ws_warn_time is not None and ws_warn_time < actual_ready:
                ws_metrics["timely_warnings"] += 1
            if bl_warn_time is not None and bl_warn_time < actual_ready:
                bl_metrics["timely_warnings"] += 1

            ws_rec = ws_last_res.recommended_run_id
            if ws_rec in catchable_backups:
                ws_metrics["workable_backups"] += 1
                if earliest_catchable and ws_rec != earliest_catchable:
                    ws_metrics["conservative_tradeoffs"] += 1
            if bl_last_rec in catchable_backups:
                bl_metrics["workable_backups"] += 1
        else:
            if ws_final_warn:
                ws_metrics["unnecessary_warnings"] += 1
            if bl_final_warn:
                bl_metrics["unnecessary_warnings"] += 1

        rows.append(
            {
                "case_id": case["case_id"],
                "orig_caught": actual_original_caught,
                "ws_status": ws_last_res.status,
                "ws_rec": ws_last_res.recommended_run_id,
                "bl_warned": bl_final_warn,
                "bl_rec": bl_last_rec,
                "earliest_catchable_backup": earliest_catchable,
            }
        )

    return {
        "total_cases": len(benchmark["cases"]),
        "missed_or_cancelled_cases": missed_cases,
        "caught_cases": caught_cases,
        "wintersafe": ws_metrics,
        "baseline_point_eta_10m": bl_metrics,
        "rows": rows,
    }


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Validate WinterSafe fixtures and run benchmark.")
    parser.add_argument("--print-benchmark", action="store_true", help="Print per-case Markdown table.")
    args = parser.parse_args()

    timetable = load_json("timetable.json")
    bands = load_json("transfer_bands.json")
    replay = load_json("demo_replay.json")
    expected = load_json("expected_outcomes.json")
    mocks = load_json("mock_api_responses.json")
    edge_cases = load_json("edge_cases.json")
    benchmark = load_json("benchmark_cases.json")

    validate_demo_replay(timetable, bands, replay, expected, mocks)
    print("[PASS] demo_replay.json, expected_outcomes.json, and mock_api_responses.json reconciled.")

    validate_edge_cases(timetable, bands, edge_cases)
    print(f"[PASS] All {len(edge_cases['cases'])} Section-7 edge cases verified.")

    summary = run_benchmark(bands, benchmark)
    print(
        f"[PASS] Synthetic Replay Benchmark ({summary['total_cases']} cases: "
        f"{summary['missed_or_cancelled_cases']} disrupted/missed, {summary['caught_cases']} caught)"
    )
    print("       WinterSafe:", summary["wintersafe"])
    print("       Baseline  :", summary["baseline_point_eta_10m"])

    if args.print_benchmark:
        print("\n| Case | Orig Caught | WinterSafe Status | WinterSafe Rec | Baseline Warned | Baseline Rec | Earliest Catchable |")
        print("| --- | --- | --- | --- | --- | --- | --- |")
        for row in summary["rows"]:
            print(
                f"| {row['case_id']} | {row['orig_caught']} | {row['ws_status']} | "
                f"{row['ws_rec']} | {row['bl_warned']} | {row['bl_rec']} | {row['earliest_catchable_backup']} |"
            )


if __name__ == "__main__":
    main()
