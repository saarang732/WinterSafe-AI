#!/usr/bin/env python3
"""Benchmark the production WinterSafe decision engine."""

from __future__ import annotations

import argparse
import json
import sys

from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(REPO_ROOT))

from backend.decision_engine import evaluate_trip

from scripts.validate_fixtures import (
    load_json,
    parse_ist,
    evaluate_reference,
    run_benchmark as run_reference_benchmark,
)


ORIGINAL_RUN_ID = "2026-12-20:WS-212"
INBOUND_RUN_ID = "2026-12-20:WS-101"
STATION_ID = "DEMO_JCT"

WARNING_STATES = {"at_risk", "likely_miss"}


def empty_metrics():
    return {
        "timely_warnings": 0,
        "unnecessary_warnings": 0,
        "workable_backups": 0,
        "conservative_tradeoffs": 0,
    }


def latest_observations(observations, evaluated_at):

    latest = {}

    for obs in observations:

        observed_at = parse_ist(obs["observed_at"])

        if observed_at > evaluated_at:
            continue

        if obs["stop_id"] != STATION_ID:
            continue

        run_id = obs["run_id"]

        previous = latest.get(run_id)

        if (
            previous is None
            or observed_at > parse_ist(previous["observed_at"])
        ):
            latest[run_id] = obs

    return latest


def service_code(run_id):

    if run_id is None:
        return None

    return run_id.split(":")[-1]


def iso(value):

    if value is None:
        return None

    return value.isoformat()


def compare_evaluations(production, reference):

    production_data = asdict(production)
    reference_data = asdict(reference)

    differences = {}

    for key in reference_data:

        if production_data.get(key) != reference_data[key]:

            differences[key] = {
                "production": production_data.get(key),
                "reference": reference_data[key],
            }

    return differences


def run_production_benchmark(bands, benchmark):

    services = benchmark[
        "extended_corridor_onward_services"
    ]

    metrics = empty_metrics()

    caught_cases = 0
    missed_cases = 0

    total_evaluations = 0

    mismatches = []
    rows = []

    for case in benchmark["cases"]:

        case_id = case["case_id"]

        actuals = case["scripted_actuals"]

        actual_arrival = parse_ist(
            actuals["actual_inbound_arrival"]
        )

        actual_ready = actual_arrival + timedelta(
            minutes=int(
                actuals["actual_walk_and_board_minutes"]
            )
        )

        actual_departures = actuals[
            "actual_onward_departures"
        ]

        original_actual = actual_departures[
            ORIGINAL_RUN_ID
        ]

        original_caught = (
            original_actual != "cancelled"
            and actual_ready <= parse_ist(original_actual)
        )

        if original_caught:
            caught_cases += 1
        else:
            missed_cases += 1

        catchable_backups = []

        for service in services:

            run_id = service["run_id"]

            if run_id == ORIGINAL_RUN_ID:
                continue

            actual_departure = actual_departures[run_id]

            if actual_departure == "cancelled":
                continue

            if actual_ready <= parse_ist(actual_departure):

                catchable_backups.append(run_id)

        catchable_backups.sort(
            key=lambda run_id: parse_ist(
                actual_departures[run_id]
            )
        )

        earliest_catchable = (
            catchable_backups[0]
            if catchable_backups
            else None
        )

        first_warning = None
        final_result = None

        checkpoints = []

        for timestamp in case["cadence_times"]:

            evaluated_at = parse_ist(timestamp)

            active = latest_observations(
                case["observations"],
                evaluated_at,
            )

            inbound_obs = active.get(INBOUND_RUN_ID)

            onward_obs = {
                run_id: obs
                for run_id, obs in active.items()
                if run_id != INBOUND_RUN_ID
            }

            arguments = {
                "evaluated_at": evaluated_at,
                "inbound_obs": inbound_obs,
                "onward_services": services,
                "onward_obs_by_run": onward_obs,
                "original_run_id": ORIGINAL_RUN_ID,
                "station_id": STATION_ID,
                "transfer_preference": case[
                    "transfer_preference"
                ],
                "bands_cfg": bands,
            }

            # Execute the actual production engine.
            result = evaluate_trip(**arguments)

            # Compare against the unchanged reference.
            reference = evaluate_reference(**arguments)

            total_evaluations += 1

            differences = compare_evaluations(
                result,
                reference,
            )

            if differences:

                mismatches.append({
                    "case_id": case_id,
                    "evaluated_at": timestamp,
                    "differences": differences,
                })

            final_result = result

            if (
                result.status in WARNING_STATES
                and first_warning is None
            ):
                first_warning = evaluated_at

            checkpoints.append({
                "evaluated_at": timestamp,
                "status": result.status,
                "freshness": result.freshness_state,
                "margin_minutes": result.margin_minutes,
                "recommended_run_id": (
                    result.recommended_run_id
                ),
                "recommended_margin_minutes": (
                    result.recommended_margin_minutes
                ),
            })

        if final_result is None:

            raise ValueError(
                f"No cadence evaluations for {case_id}"
            )

        final_warning = (
            final_result.status in WARNING_STATES
        )

        recommended = final_result.recommended_run_id

        timely_warning = (
            not original_caught
            and first_warning is not None
            and first_warning < actual_ready
        )

        workable_backup = (
            not original_caught
            and recommended in catchable_backups
        )

        unnecessary_warning = (
            original_caught and final_warning
        )

        conservative_tradeoff = (
            workable_backup
            and earliest_catchable is not None
            and recommended != earliest_catchable
        )

        if timely_warning:
            metrics["timely_warnings"] += 1

        if workable_backup:
            metrics["workable_backups"] += 1

        if unnecessary_warning:
            metrics["unnecessary_warnings"] += 1

        if conservative_tradeoff:
            metrics["conservative_tradeoffs"] += 1

        rows.append({
            "case_id": case_id,
            "scenario_name": case["scenario_name"],
            "original_caught": original_caught,
            "actual_ready": iso(actual_ready),
            "first_warning_at": iso(first_warning),
            "ever_warned": first_warning is not None,
            "final_status": final_result.status,
            "final_margin_minutes": (
                final_result.margin_minutes
            ),
            "recommended_run_id": recommended,
            "earliest_catchable_backup": earliest_catchable,
            "timely_warning": timely_warning,
            "workable_backup": workable_backup,
            "unnecessary_warning": unnecessary_warning,
            "conservative_tradeoff": conservative_tradeoff,
            "checkpoints": checkpoints,
        })

    reference_summary = run_reference_benchmark(
        bands,
        benchmark,
    )

    baseline_rows = {
        row["case_id"]: row
        for row in reference_summary["rows"]
    }

    for row in rows:

        baseline_row = baseline_rows[row["case_id"]]

        row["baseline_warned"] = baseline_row[
            "bl_warned"
        ]

        row["baseline_recommended_run_id"] = (
            baseline_row["bl_rec"]
        )

    return {
        "benchmark_id": benchmark["benchmark_id"],
        "is_synthetic": True,
        "engine": "backend.decision_engine.evaluate_trip",
        "total_cases": len(benchmark["cases"]),
        "total_evaluations": total_evaluations,
        "missed_or_cancelled_cases": missed_cases,
        "caught_cases": caught_cases,
        "production_wintersafe": metrics,
        "reference_wintersafe": reference_summary[
            "wintersafe"
        ],
        "baseline_point_eta_10m": reference_summary[
            "baseline_point_eta_10m"
        ],
        "reference_consistency": {
            "matching_evaluations": (
                total_evaluations - len(mismatches)
            ),
            "mismatch_count": len(mismatches),
            "metrics_match": (
                metrics == reference_summary["wintersafe"]
            ),
            "mismatches": mismatches,
        },
        "caught_cases_ever_warned": sum(
            row["original_caught"] and row["ever_warned"]
            for row in rows
        ),
        "rows": rows,
    }


def percentage(numerator, denominator):

    if denominator == 0:
        return "N/A"

    return f"{100 * numerator / denominator:.1f}%"


def print_summary(summary):

    production = summary["production_wintersafe"]

    baseline = summary["baseline_point_eta_10m"]

    missed = summary["missed_or_cancelled_cases"]
    caught = summary["caught_cases"]

    print("\n" + "=" * 65)
    print("WINTERSAFE AI - PRODUCTION ENGINE BENCHMARK")
    print("=" * 65)

    print("Dataset: Synthetic replay scenarios")
    print("Cases:", summary["total_cases"])
    print("Cadence evaluations:", summary["total_evaluations"])
    print("Missed/cancelled:", missed)
    print("Caught:", caught)

    print("\nMetric                         WinterSafe   Baseline")
    print("-" * 65)

    for key, label in (
        ("timely_warnings", "Timely warnings"),
        ("unnecessary_warnings", "Unnecessary final warnings"),
        ("workable_backups", "Workable backups"),
        ("conservative_tradeoffs", "Conservative trade-offs"),
    ):

        print(
            f"{label:<30}"
            f"{production[key]:<13}"
            f"{baseline[key]}"
        )

    print("\nTimely warning rate:")

    print(
        "  WinterSafe:",
        percentage(production["timely_warnings"], missed),
    )

    print(
        "  Baseline:  ",
        percentage(baseline["timely_warnings"], missed),
    )

    print("\nWorkable backup rate:")

    print(
        "  WinterSafe:",
        percentage(production["workable_backups"], missed),
    )

    print(
        "  Baseline:  ",
        percentage(baseline["workable_backups"], missed),
    )

    print("\nUnnecessary final warning rate:")

    print(
        "  WinterSafe:",
        percentage(production["unnecessary_warnings"], caught),
    )

    print(
        "  Baseline:  ",
        percentage(baseline["unnecessary_warnings"], caught),
    )

    print(
        "\nCaught cases ever marked at risk:",
        summary["caught_cases_ever_warned"],
    )

    consistency = summary["reference_consistency"]

    print("\nReference consistency:")

    print(
        "  Matching evaluations:",
        consistency["matching_evaluations"],
    )

    print(
        "  Mismatches:",
        consistency["mismatch_count"],
    )

    print(
        "  Aggregate metrics match:",
        consistency["metrics_match"],
    )

    print("=" * 65)


def print_case_table(summary):

    print("\nPER-CASE RESULTS\n")

    print(
        "| Case | Original caught | Production status | "
        "Production backup | Baseline backup |"
    )

    print("|---|---|---|---|---|")

    for row in summary["rows"]:

        print(
            f"| {row['case_id']} "
            f"| {row['original_caught']} "
            f"| {row['final_status']} "
            f"| {service_code(row['recommended_run_id'])} "
            f"| {service_code(row['baseline_recommended_run_id'])} |"
        )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--print-cases",
        action="store_true",
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=None,
    )

    args = parser.parse_args()

    bands = load_json("transfer_bands.json")

    benchmark = load_json("benchmark_cases.json")

    summary = run_production_benchmark(
        bands,
        benchmark,
    )

    print_summary(summary)

    if args.print_cases:
        print_case_table(summary)

    if args.output is not None:

        args.output.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        args.output.write_text(
            json.dumps(
                summary,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )

        print("\nResults saved to:", args.output)

    consistency = summary["reference_consistency"]

    if (
        consistency["mismatch_count"] != 0
        or not consistency["metrics_match"]
    ):

        print("\n[FAIL] Production/reference mismatch.")

        raise SystemExit(1)

    print("\n[PASS] Production benchmark verified.")


if __name__ == "__main__":
    main()