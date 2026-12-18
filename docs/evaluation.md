# WinterSafe AI — Technical Evaluation

## 1. Evaluation Objective

WinterSafe AI evaluates whether uncertainty-aware connection
decisions can improve passenger guidance during fog-related
railway disruptions compared with a simplified point-ETA approach.

The evaluation focuses on:

- Timely identification of connection risk.
- Selection of timing-feasible backup trains.
- Handling stale observations.
- Personalized platform transfer estimation.
- Explainable backup withdrawal.
- Conservative decision-making trade-offs.

## 2. Benchmark Methodology

The benchmark contains 14 synthetic railway scenarios and
36 decision evaluations.

Of these scenarios:

- 10 involve missed or cancelled connections.
- 4 involve successfully caught original connections.

Both approaches receive the same synthetic observations
and timetable information.

### WinterSafe AI

The production decision engine uses:

- Arrival and departure intervals.
- Observation freshness.
- Platform-dependent transfer intervals.
- Passenger walking preferences.
- Conservative connection margins.
- Dynamic backup selection.
- Explainable recommendation changes.

### Point-ETA Baseline

The baseline uses a single estimated arrival time and
a fixed 10-minute transfer duration.

It represents a simplified conventional approach rather
than a specific commercial railway application.

## 3. Quantitative Results

| Metric | WinterSafe AI | Baseline |
|---|---:|---:|
| Timely warnings | 10/10 | 2/10 |
| Timely warning rate | 100% | 20% |
| Workable backups | 10/10 | 6/10 |
| Workable backup rate | 100% | 60% |
| Unnecessary final warnings | 1/4 | 0/4 |
| Conservative backup choices | 3/10 | 0/10 |

![Benchmark performance](assets/benchmark_performance.png)

WinterSafe achieved an improvement of 80 percentage points
in timely warning rate and 40 percentage points in workable
backup rate on this synthetic benchmark.

These results demonstrate the potential benefits of
incorporating uncertainty and platform-dependent transfer
durations into connection decisions.

## 4. Decision-Making Trade-offs

WinterSafe intentionally prioritizes conservative
connection feasibility.

This can result in:

- Temporary warnings during uncertain conditions.
- Recommendations for later but more reliable trains.
- Reduced reliance on optimistic arrival estimates.

One of the four caught connections retained an unnecessary
warning at the final evaluation.

Two caught connections experienced a risk warning at some
point during their evaluation.

Three disrupted scenarios received a later backup than
the earliest train that was actually catchable.

![Decision trade-offs](assets/benchmark_tradeoffs.png)

These outcomes demonstrate the cost of prioritizing
reliability under uncertainty.

## 5. Canonical Replay

The demonstration follows a passenger attempting to
catch WS-212 at 18:12.

| Time (IST) | Status | Original margin | Backup | Backup margin |
|---|---|---:|---|---:|
| 17:35 | On track | +4 min | WS-218 | +10 min |
| 17:46 | At risk | -4 min | WS-218 | +2 min |
| 17:47 | At risk | -4 min | WS-218 | +2 min |
| 17:49 | Likely miss | -12 min | WS-242 | +18 min |

![Connection margin](assets/connection_margin.png)

The replay demonstrates that an unchanged raw ETA does
not necessarily imply unchanged connection risk.

When observations become stale, WinterSafe increases
the estimated uncertainty and recalculates feasibility.

### Checkpoint 1 — Fresh Observation

- Estimated arrival: 17:48–17:52.
- Inbound platform: 2.
- Transfer duration: 12–16 minutes.
- Boarding-ready window: 18:00–18:08.
- Original departure: 18:12.
- Conservative margin: +4 minutes.
- Decision: ON_TRACK.

### Checkpoint 2 — Observation Becomes Stale

- No new observation for 11 minutes.
- Upper ETA bound widened by 8 minutes.
- Effective arrival interval: 17:48–18:00.
- Boarding-ready window: 18:00–18:16.
- Original connection margin: -4 minutes.
- Recommended backup: WS-218 at 18:18.
- Backup margin: +2 minutes.
- Decision: AT_RISK.

### Checkpoint 3 — Persistent Risk

- No new observation for 12 minutes.
- Uncertainty remains elevated.
- Original connection remains at risk.
- WS-218 remains timing-feasible with a two-minute margin.
- The planned alert policy triggers a heads-up after two
  consecutive risk checks.

### Checkpoint 4 — ETA and Platform Change

- Updated arrival interval: 17:56–18:02.
- Inbound platform changes from 2 to 8.
- Transfer duration increases to 18–22 minutes.
- Boarding-ready window: 18:14–18:24.
- Original connection margin: -12 minutes.
- Previous backup margin: -6 minutes.
- Replacement backup: WS-242 at 18:42.
- Replacement margin: +18 minutes.
- Decision: LIKELY_MISS.

## 6. Explainable Backup Withdrawal

At 17:47, WS-218 remains reachable with a conservative
margin of two minutes.

A subsequent observation introduces:

- A two-minute increase in the latest estimated arrival.
- A six-minute increase in maximum transfer duration.

The combined eight-minute margin loss makes the previous
backup infeasible under conservative bounds.

| Component | Margin impact |
|---|---:|
| Previous WS-218 margin | +2 min |
| Later estimated arrival | -2 min |
| Longer platform transfer | -6 min |
| Updated WS-218 margin | -6 min |
| Replacement WS-242 margin | +18 min |

WinterSafe withdraws WS-218 and recommends WS-242,
which provides an 18-minute conservative margin.

![Backup withdrawal](assets/backup_withdrawal.png)

This demonstrates that WinterSafe can explain both
what changed and why the recommendation changed.

## 7. Interval-Based Reasoning

WinterSafe calculates a boarding-ready interval using
estimated arrival and transfer intervals.

Let:

- A_min and A_max represent the arrival interval.
- T_min and T_max represent the transfer interval.
- D_min and D_max represent the departure interval.

The boarding-ready interval is calculated as:

    R_min = A_min + T_min
    R_max = A_max + T_max

The conservative connection margin is:

    Margin = D_min - R_max

The personalized arrival cutoff is:

    Arrival cutoff = D_min - T_max

A connection is classified by comparing the readiness
interval with the onward departure interval.

| Condition | Classification |
|---|---|
| Latest readiness <= earliest departure | ON_TRACK |
| Earliest readiness > latest departure, with credible timing evidence | LIKELY_MISS |
| Overlapping intervals or insufficient confidence for a likely miss | AT_RISK |
| Insufficient credible timing information | STATUS_UNAVAILABLE |

Cancellation and actual departure states are handled
separately.

![Passenger readiness](assets/readiness_windows.png)

This avoids treating a single estimated arrival time
as a guaranteed outcome.

## 8. Software Verification

The local implementation has been verified through:

| Verification method | Result |
|---|---:|
| Automated tests | 116/116 passed |
| HTTP acceptance checks | 67/67 passed |
| Reference edge cases | 14/14 passed |
| Production/reference evaluations | 36/36 matched |
| Benchmark mismatches | 0 |
| Replay smoke test | Passed |
| Manual observation smoke test | Passed |
| Authentication checks | Passed |
| Python compilation | Passed |

The HTTP acceptance suite verifies:

- Trip creation and retrieval.
- Canonical replay progression.
- Numerical connection margins.
- Backup recommendation accuracy.
- Backup withdrawal.
- Manual observation processing.
- Duplicate observation rejection.
- Out-of-order observation rejection.
- Inbound cancellation handling.
- Extra walking time preferences.
- Bearer-token authorization.
- Request validation.
- Decision retrieval from the local store.

These results establish implementation consistency
for the tested scenarios.

## 9. Limitations

- The benchmark uses synthetic scenarios.
- The sample size is limited.
- Transfer durations are heuristic estimates.
- Freshness thresholds are configurable heuristics.
- Estimated intervals are not calibrated probabilities.
- Conservative decisions can produce unnecessary warnings.
- Some recommendations may select later trains than
  passengers could actually catch.
- Live railway data integration is outside the current
  prototype scope.
- Ticket and seat availability are not verified.
- Timing feasibility does not guarantee boarding.
- Real-world prediction accuracy requires evaluation
  using actual railway observations.
- Local verification does not establish live AWS
  deployment or notification delivery reliability.

## 10. Reproducibility

All benchmark results and visualizations can be
reproduced using the repository.

### Run the production benchmark

    python scripts/benchmark_production.py

### Validate reference fixtures

    python scripts/validate_fixtures.py

### Generate evaluation visualizations

    python -m pip install matplotlib
    python scripts/generate_benchmark_charts.py

### Run automated tests

    python -m pytest tests/ -q

### Start the local HTTP API

    python -m scripts.local_api_server

### Run HTTP acceptance checks

In a second terminal:

    python scripts/acceptance_test.py

### Run acceptance checks against a deployed API

    python scripts/acceptance_test.py --base-url "<API_URL>"

## 11. Evaluation Artifacts

| Artifact | Location |
|---|---|
| Production decision engine | `backend/decision_engine.py` |
| Shared decision builder | `backend/decision_builder.py` |
| Benchmark implementation | `scripts/benchmark_production.py` |
| Benchmark results | `docs/benchmark-results.json` |
| Benchmark scenarios | `fixtures/v1/benchmark_cases.json` |
| Reference outcomes | `fixtures/v1/expected_outcomes.json` |
| Visualization generator | `scripts/generate_benchmark_charts.py` |
| Generated visualizations | `docs/assets/` |
| HTTP acceptance suite | `scripts/acceptance_test.py` |
| Algorithm documentation | `docs/decision-engine.md` |

## Conclusion

WinterSafe AI demonstrates an uncertainty-aware approach
to railway connection decisions.

Within the synthetic benchmark, it identifies more
disrupted connections in time and recommends more
workable alternatives than the simplified point-ETA
baseline, while explicitly accounting for the trade-offs
of conservative decision-making.

By combining interval-based reasoning, observation
freshness, personalized transfer estimation and
explainable backup selection, WinterSafe transforms
uncertain railway timing information into actionable
passenger guidance.