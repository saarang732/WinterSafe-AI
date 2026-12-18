"""
WinterSafe AI - Benchmark and decision visualizations.

Run from the repository root:
    python scripts/generate_benchmark_charts.py

All charts are generated from existing benchmark
and expected-outcome JSON files.
"""

from __future__ import annotations

import json
from pathlib import Path
from datetime import datetime

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np


# ==========================================================
# Configuration
# ==========================================================

ROOT = Path(__file__).resolve().parents[1]

BENCHMARK_PATH = ROOT / "docs" / "benchmark-results.json"

REPLAY_PATH = (
    ROOT / "fixtures" / "v1" / "expected_outcomes.json"
)

OUTPUT = ROOT / "docs" / "assets"

OUTPUT.mkdir(parents=True, exist_ok=True)


# ==========================================================
# Load project data
# ==========================================================

with BENCHMARK_PATH.open(encoding="utf-8") as file:
    benchmark = json.load(file)

with REPLAY_PATH.open(encoding="utf-8") as file:
    replay = json.load(file)

winter = benchmark["production_wintersafe"]
baseline = benchmark["baseline_point_eta_10m"]

missed = benchmark["missed_or_cancelled_cases"]
caught = benchmark["caught_cases"]
total = benchmark["total_cases"]

checkpoints = replay["checkpoints"]

decisions = [
    checkpoint["decision"]
    for checkpoint in checkpoints
]


# ==========================================================
# Styling
# ==========================================================

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 11,
    "axes.titlesize": 19,
    "axes.titleweight": "bold",
    "axes.labelsize": 12,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "savefig.facecolor": "white",
})


def save_chart(fig, filename):

    path = OUTPUT / filename

    fig.savefig(
        path,
        dpi=300,
        bbox_inches="tight",
        pad_inches=0.25,
    )

    plt.close(fig)

    print(f"[OK] Generated {path.relative_to(ROOT)}")


def add_footer(fig, text):

    fig.text(
        0.5,
        0.025,
        text,
        ha="center",
        fontsize=9,
        color="#555555",
    )


def clock(value):

    return datetime.fromisoformat(value).strftime("%H:%M")


def minutes_between(start, end):

    return (
        datetime.fromisoformat(end)
        - datetime.fromisoformat(start)
    ).total_seconds() / 60


# ==========================================================
# Chart 1: Benchmark performance
# ==========================================================

def performance_chart():

    labels = [
        "Timely warnings",
        "Workable backups",
    ]

    winter_rates = [
        winter["timely_warnings"] / missed * 100,
        winter["workable_backups"] / missed * 100,
    ]

    baseline_rates = [
        baseline["timely_warnings"] / missed * 100,
        baseline["workable_backups"] / missed * 100,
    ]

    x = np.arange(len(labels))
    width = 0.32

    fig, ax = plt.subplots(figsize=(10, 6))

    first = ax.bar(
        x - width / 2,
        winter_rates,
        width,
        label="WinterSafe AI",
    )

    second = ax.bar(
        x + width / 2,
        baseline_rates,
        width,
        label="Point-ETA baseline",
    )

    ax.bar_label(
        first,
        labels=[f"{v:.0f}%" for v in winter_rates],
        padding=5,
        fontsize=13,
        fontweight="bold",
    )

    ax.bar_label(
        second,
        labels=[f"{v:.0f}%" for v in baseline_rates],
        padding=5,
        fontsize=13,
        fontweight="bold",
    )

    ax.set_title(
        "WinterSafe AI vs. Conventional Baseline",
        pad=20,
    )

    ax.set_ylabel("Success rate (%)")
    ax.set_xticks(x, labels)
    ax.set_ylim(0, 125)
    ax.set_yticks(range(0, 101, 20))

    ax.grid(axis="y", alpha=0.2)
    ax.set_axisbelow(True)

    ax.legend(
        loc="upper center",
        ncol=2,
        frameon=False,
    )

    add_footer(
        fig,
        f"Synthetic benchmark: {total} scenarios; "
        f"{missed} missed/cancelled connections. "
        "Not real-world accuracy.",
    )

    fig.subplots_adjust(bottom=0.16)

    save_chart(fig, "benchmark_performance.png")


# ==========================================================
# Chart 2: Algorithm trade-offs
# ==========================================================

def tradeoff_chart():

    labels = [
        "Unnecessary\nfinal warnings",
        "Conservative\nbackup choices",
    ]

    winter_values = [
        winter["unnecessary_warnings"],
        winter["conservative_tradeoffs"],
    ]

    baseline_values = [
        baseline["unnecessary_warnings"],
        baseline["conservative_tradeoffs"],
    ]

    x = np.arange(len(labels))
    width = 0.32

    fig, ax = plt.subplots(figsize=(10, 6))

    first = ax.bar(
        x - width / 2,
        winter_values,
        width,
        label="WinterSafe AI",
    )

    second = ax.bar(
        x + width / 2,
        baseline_values,
        width,
        label="Point-ETA baseline",
    )

    ax.bar_label(
        first,
        padding=5,
        fontsize=14,
        fontweight="bold",
    )

    ax.bar_label(
        second,
        padding=5,
        fontsize=14,
        fontweight="bold",
    )

    ax.set_title(
        "The Cost of Conservative Decisions",
        pad=20,
    )

    ax.set_ylabel("Number of scenarios")
    ax.set_xticks(x, labels)

    ax.set_ylim(
        0,
        max(winter_values + baseline_values) + 2,
    )

    ax.set_yticks(
        range(
            max(winter_values + baseline_values) + 3
        )
    )

    ax.grid(axis="y", alpha=0.2)
    ax.set_axisbelow(True)

    ax.legend(
        loc="upper center",
        ncol=2,
        frameon=False,
    )

    add_footer(
        fig,
        f"Unnecessary final warnings: "
        f"{winter['unnecessary_warnings']}/{caught} "
        "caught connections. "
        f"Conservative backup choices: "
        f"{winter['conservative_tradeoffs']}/{missed} "
        "disrupted connections.",
    )

    fig.subplots_adjust(bottom=0.19)

    save_chart(fig, "benchmark_tradeoffs.png")


# ==========================================================
# Chart 3: Connection margin timeline
# ==========================================================

def margin_chart():

    times = [
        clock(d["evaluated_at"])
        for d in decisions
    ]

    original = [
        d["original_service"]["margin_minutes"]
        for d in decisions
    ]

    backups = [
        d["recommended_candidate"]["margin_minutes"]
        for d in decisions
    ]

    services = [
        d["recommended_candidate"]["service_code"]
        for d in decisions
    ]

    statuses = [
        d["status_label"]
        for d in decisions
    ]

    x = np.arange(len(times))

    fig, ax = plt.subplots(figsize=(12, 6))

    ax.plot(
        x,
        original,
        marker="o",
        linewidth=3,
        markersize=9,
        label="Original connection: WS-212",
    )

    # Break the line whenever the recommended train changes.
    # This avoids implying that two different trains are one.
    start = 0

    for i in range(1, len(services) + 1):

        if i == len(services) or services[i] != services[start]:

            ax.plot(
                x[start:i],
                backups[start:i],
                marker="s",
                linewidth=3,
                markersize=9,
                label=f"Recommended: {services[start]}",
            )

            start = i

    ax.axhline(
        0,
        linestyle="--",
        linewidth=1.5,
        color="#555555",
        label="Feasibility boundary",
    )

    for i, value in enumerate(original):

        ax.annotate(
            f"{value:+} min",
            (x[i], value),
            xytext=(0, -20),
            textcoords="offset points",
            ha="center",
            fontweight="bold",
        )

    for i, value in enumerate(backups):

        ax.annotate(
            f"{value:+} min",
            (x[i], value),
            xytext=(0, 12),
            textcoords="offset points",
            ha="center",
            fontweight="bold",
        )

    ax.set_xticks(
        x,
        [
            f"{time}\n{status}"
            for time, status in zip(times, statuses)
        ],
    )

    ax.set_title(
        "How Fog Silence and Platform Changes Affect Risk",
        pad=20,
    )

    ax.set_ylabel("Conservative margin (minutes)")
    ax.set_xlabel("Replay checkpoints (IST)")
    ax.set_ylim(-18, 25)

    ax.grid(axis="y", alpha=0.2)

    ax.legend(
        loc="upper left",
        frameon=False,
    )

    add_footer(
        fig,
        "Synthetic replay | Checkpoints equally spaced "
        "for readability; elapsed times are not uniform.",
    )

    fig.subplots_adjust(bottom=0.22)

    save_chart(fig, "connection_margin.png")


# ==========================================================
# Chart 4: Backup withdrawal
# ==========================================================

def withdrawal_chart():

    previous = decisions[-2]
    current = decisions[-1]

    withdrawn = current["withdrawn_candidate"]
    replacement = current["recommended_candidate"]

    previous_margin = withdrawn[
        "previous_margin_minutes"
    ]

    new_margin = withdrawn["new_margin_minutes"]

    eta_change = minutes_between(
        previous["inbound"]["eta_effective"]["latest"],
        current["inbound"]["eta_effective"]["latest"],
    )

    transfer_change = (
        current["transfer_band"]["max_minutes"]
        - previous["transfer_band"]["max_minutes"]
    )

    after_eta = previous_margin - eta_change

    labels = [
        f"{withdrawn['service_code']}\nPrevious margin",
        "Later ETA",
        "Longer transfer",
        f"{withdrawn['service_code']}\nWithdrawn",
        f"{replacement['service_code']}\nReplacement",
    ]

    values = [
        previous_margin,
        -eta_change,
        -transfer_change,
        new_margin,
        replacement["margin_minutes"],
    ]

    bottoms = [
        0,
        previous_margin,
        after_eta,
        0,
        0,
    ]

    fig, ax = plt.subplots(figsize=(12, 6))

    for i, (value, bottom) in enumerate(
        zip(values, bottoms)
    ):

        ax.bar(
            i,
            value,
            bottom=bottom,
            width=0.58,
        )

        endpoint = bottom + value

        ax.annotate(
            f"{value:+.0f} min",
            (i, endpoint),
            xytext=(0, 8 if value >= 0 else -18),
            textcoords="offset points",
            ha="center",
            fontweight="bold",
            fontsize=12,
        )

    for i, level in enumerate([
        previous_margin,
        after_eta,
        new_margin,
    ]):
        ax.plot(
            [i + 0.29, i + 0.71],
            [level, level],
            linestyle="--",
            color="#64748B",
            linewidth=1.3,
        )


    ax.axhline(
        0,
        linestyle="--",
        color="#555555",
        linewidth=1.5,
    )

    ax.set_xticks(range(len(labels)), labels)

    ax.set_title(
        "Why WinterSafe Withdraws an Earlier Backup",
        pad=20,
    )

    ax.set_ylabel("Margin / margin change (minutes)")
    ax.set_ylim(-12, 24)
    ax.grid(axis="y", alpha=0.2)
    ax.set_axisbelow(True)

    add_footer(
        fig,
        "Synthetic replay | Replacement is timing-feasible "
        "under estimated bounds; ticket availability unverified.",
    )

    fig.subplots_adjust(bottom=0.20)

    save_chart(fig, "backup_withdrawal.png")


# ==========================================================
# Chart 5: Passenger readiness windows
# ==========================================================

def readiness_chart():

    origin = min(
        datetime.fromisoformat(
            d["ready_window"]["earliest"]
        )
        for d in decisions
    )

    def offset(value):

        return (
            datetime.fromisoformat(value) - origin
        ).total_seconds() / 60

    fig, ax = plt.subplots(figsize=(12, 6))

    labels = []

    status_colors = {
        "on_track": "#16A34A",
        "at_risk": "#D97706",
        "likely_miss": "#DC2626",
        "status_unavailable": "#64748B",
    }

    for i, decision in enumerate(decisions):

        ready = decision["ready_window"]

        start = offset(ready["earliest"])
        end = offset(ready["latest"])

        ax.barh(
            i,
            end - start,
            left=start,
            height=0.42,
            color=status_colors.get(
                decision["status"],
                "#64748B",
            ),
            alpha=0.9,
        )

        ax.text(
            (start + end) / 2,
            i,
            f"{clock(ready['earliest'])} - "
            f"{clock(ready['latest'])}",
            ha="center",
            va="center",
            color="white",
            fontweight="bold",
        )

        labels.append(
            f"{clock(decision['evaluated_at'])} | "
            f"{decision['status_label']}"
        )

    departures = {}

    for decision in decisions:

        for service in (
            decision["original_service"],
            decision["recommended_candidate"],
        ):

            departures[service["service_code"]] = (
                service["departure_window"]["earliest"]
            )

    departure_styles = ["--", "-.", ":"]

    for i, (service, departure) in enumerate(
        departures.items()
    ):
        position = offset(departure)

        ax.axvline(
            position,
            linestyle=departure_styles[
                i % len(departure_styles)
            ],
            linewidth=2,
            label=f"{service} | {clock(departure)}",
        )

    from datetime import timedelta

    end_limit = int(
        max(offset(d) for d in departures.values())
    ) + 4

    ticks = np.arange(0, end_limit, 5)

    ax.set_xticks(
        ticks,
        [
            (
                origin + timedelta(minutes=int(tick))
            ).strftime("%H:%M")
            for tick in ticks
        ],
    )

    ax.set_yticks(
        range(len(labels)),
        labels,
    )

    ax.invert_yaxis()

    ax.set_xlim(-1, end_limit)

    ax.set_title(
        "Passenger Readiness vs. Train Departures",
        pad=20,
    )

    ax.set_xlabel("Time at interchange station (IST)")

    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, -0.15),
        ncol=3,
        frameon=False,
    )

    ax.grid(axis="x", alpha=0.2)

    add_footer(
        fig,
        "Synthetic replay | Bars represent estimated "
        "boarding-ready intervals, not probability distributions.",
    )

    fig.subplots_adjust(bottom=0.28)

    save_chart(fig, "readiness_windows.png")


# ==========================================================
# Main
# ==========================================================

def main():

    print("=" * 65)
    print("WINTERSAFE AI - BENCHMARK VISUALIZATIONS")
    print("=" * 65)

    assert benchmark["is_synthetic"] is True
    assert replay["is_synthetic"] is True

    performance_chart()
    tradeoff_chart()
    margin_chart()
    withdrawal_chart()
    readiness_chart()

    print()
    print("[PASS] All five charts generated successfully.")
    print(f"Output directory: {OUTPUT}")


if __name__ == "__main__":
    main()