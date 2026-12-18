# WinterSafe AI — Decision Engine

## 1. Overview

WinterSafe AI is an uncertainty-aware railway connection
decision system designed for disrupted winter journeys.

Instead of relying on a single estimated arrival time,
WinterSafe evaluates arrival uncertainty, observation freshness,
platform-dependent transfer durations and alternative services.

The engine is deterministic, explainable and independent
of external AI inference services.

## 2. Architecture

The decision pipeline consists of:

1. Observation ingestion and validation.
2. Latest observation selection.
3. Observation freshness classification.
4. Effective arrival interval estimation.
5. Platform-aware transfer estimation.
6. Connection feasibility evaluation.
7. Alternative service selection.
8. Backup withdrawal and explanation.
9. API-compatible decision generation.

### Module responsibilities

| Module | Responsibility |
|---|---|
| backend/decision_engine.py | Mathematical decision algorithms |
| backend/decision_builder.py | Shared API responses and explanations |
| backend/replay.py | Computational replay |
| backend/app.py | API and manual observation integration |
| backend/store.py | Observation and decision persistence |
| scripts/benchmark_production.py | Production engine benchmarking |
| docs/benchmark-results.json | Machine-readable benchmark results |

## 3. Mathematical Decision Model

Let:

- Al = earliest estimated inbound arrival
- Au = latest estimated inbound arrival
- Tl = minimum transfer duration
- Tu = maximum transfer duration
- Dl = earliest onward departure
- Du = latest onward departure

### Passenger readiness interval

    Ready earliest = Al + Tl
    Ready latest   = Au + Tu

### Conservative arrival cutoff

    Arrival cutoff = Dl - Tu

### Connection margin

    Margin = Dl - Ready latest

A non-negative margin indicates that the connection clears
the conservative feasibility check under the current estimates.

A negative margin indicates that the connection cannot
be assured within the estimated intervals.

Margins are rounded down to whole minutes conservatively.
Feasibility comparisons use precise timestamps.

## 4. Connection Classification

### ON_TRACK

The latest estimated readiness time is no later than
the earliest onward departure.

    Ready latest <= Dl

### AT_RISK

The connection is not conservatively feasible, but the
available information does not establish a likely miss.

This includes uncertainty caused by overlapping intervals
and overdue observations.

### LIKELY_MISS

The earliest estimated readiness time exceeds the latest
onward departure, supported by fresh or actual arrival
information.

    Ready earliest > Du

Original service cancellation and departure are also
considered in the classification.

### STATUS_UNAVAILABLE

Credible inbound timing information is missing, expired
or invalidated by inbound cancellation.

## 5. Observation Freshness

| Observation age | Classification |
|---|---|
| Up to 10 minutes | Fresh |
| Over 10 through 25 minutes | Stale |
| Over 25 minutes | Expired |

For stale observations:

    Effective Al = Raw Al
    Effective Au = Raw Au + 8 minutes

The widening is applied to the original observation.
It is not repeatedly accumulated during subsequent evaluations.

Freshness classification uses precise timestamp differences.

Future-dated onward observations are ignored.
Expired onward delay estimates fall back to scheduled timing.
Known cancellation remains effective until a newer valid
observation supersedes it.

## 6. Platform-Aware Transfer Model

| Transfer category | Minimum | Maximum |
|---|---:|---:|
| Same platform | 6 min | 9 min |
| Nearby platforms | 12 min | 16 min |
| Longer crossing | 18 min | 22 min |
| Unknown platform | 16 min | 24 min |

The extra-time preference adds five minutes to both bounds.

Transfer durations include the boarding allowance.

These values are configurable synthetic assumptions,
not measured railway station walking times.

## 7. Alternative Service Selection

Each alternative service is evaluated using its own departure
interval and platform-dependent transfer duration.

The engine excludes:

- The original onward service.
- Cancelled services.
- Departed services.
- Services whose earliest departure has passed.
- Services serving incompatible routes.

A conservatively feasible backup satisfies:

    Candidate earliest departure >= Candidate latest readiness

The earliest feasible remaining service is recommended.

When credible inbound timing is unavailable, an eligible
service may be displayed as a provisional option.

Inbound cancellation suppresses onward recommendations.

Ticket and seat availability remain unverified.

## 8. Dynamic Backup Withdrawal

Previously recommended services are reevaluated when
observations or evaluation times change.

When a previous backup no longer clears the feasibility
check, the engine can explain:

- Previous and current connection margins.
- Lost connection margin.
- Change in the latest arrival estimate.
- Change in maximum transfer duration.
- Cancellation or departure.
- Replacement service, if available.

This avoids silently continuing to recommend an outdated
alternative.

## 9. Canonical Demonstration

All times below are synthetic IST timestamps.

| Time | Status | Original margin | Recommended backup |
|---|---|---:|---|
| 17:35 | ON_TRACK | +4 min | WS-218 at 18:18 |
| 17:46 | AT_RISK | -4 min | WS-218 at 18:18 |
| 17:47 | AT_RISK | -4 min | WS-218 at 18:18 |
| 17:49 | LIKELY_MISS | -12 min | WS-242 at 18:42 |

At 17:49:

- The latest effective arrival moves two minutes later.
- The platform change increases the maximum transfer
  duration by six minutes.
- The previous backup margin falls from +2 to -6 minutes.
- WS-218 is withdrawn.
- WS-242 becomes the recommended replacement with a
  conservative margin of +18 minutes.

The decisions are computed by the production engine
rather than copied from static decision fixtures.

## 10. API Integration

The shared decision builder is used by computational
replay and manual observation processing.

Supported operations include:

    POST /trips
    GET /trips/{trip_id}
    POST /trips/{trip_id}/updates
    POST /trips/{trip_id}/replay/advance

The decision response includes:

- Connection status and explanation.
- Observation freshness.
- Raw and effective inbound arrival intervals.
- Platform-specific transfer estimates.
- Passenger readiness interval.
- Original service margin and arrival cutoff.
- Recommended alternative service.
- Withdrawn recommendation and explanation.
- Extra-time preference preview.
- Suggested next action.

See docs/api-contract.md for the full response contract.

## 11. Integration Interface

### Core mathematical evaluation

```python
from backend.decision_engine import evaluate_trip

result = evaluate_trip(
    evaluated_at=evaluated_at,
    inbound_obs=inbound_observation,
    onward_services=onward_services,
    onward_obs_by_run=onward_observations,
    original_run_id=original_run_id,
    station_id=station_id,
    transfer_preference="standard",
    bands_cfg=transfer_config,
)
```

### API-compatible decision generation

```python
from backend.decision_builder import build_decision

decision = build_decision(
    evaluated_at=evaluated_at,
    inbound_obs=inbound_observation,
    inbound_service=inbound_service,
    onward_services=onward_services,
    onward_obs_by_run=onward_observations,
    original_run_id=original_run_id,
    station_id=station_id,
    transfer_preference="standard",
    previous_decision=previous_decision,
)
```

Passing the previous decision enables dynamic backup
withdrawal explanations.

### Computational replay

```python
from backend.replay import compute_replay_decision

previous = compute_replay_decision(2)

decision = compute_replay_decision(
    3,
    previous_decision=previous,
)
```

The mathematical engine is independent of AWS services,
HTTP request handling and database infrastructure.

## 12. Production Benchmark

The production decision engine was evaluated against
a point-ETA baseline using 14 synthetic scenarios.

The baseline uses a point arrival estimate and a fixed
10-minute transfer duration.

Both approaches are evaluated using the same synthetic
observations, timetable and evaluation cadence.

### Dataset

- Total scenarios: 14
- Cadence evaluations: 36
- Missed or cancelled connections: 10
- Successfully caught connections: 4

### Results

| Metric | WinterSafe | Baseline |
|---|---:|---:|
| Timely warnings | 10/10 | 2/10 |
| Timely warning rate | 100% | 20% |
| Workable backups | 10/10 | 6/10 |
| Workable backup rate | 100% | 60% |
| Unnecessary final warnings | 1/4 | 0/4 |
| Conservative trade-offs | 3 | 0 |

WinterSafe achieved five times the timely warning rate
and a 40-percentage-point improvement in workable backup
rate on this synthetic benchmark.

The improvement comes with additional conservatism,
including one unnecessary final warning.

These results are not real-world railway performance
measurements or statistical guarantees.

### Reference consistency

- Matching evaluations: 36/36
- Mismatches: 0
- Aggregate metrics match: True

## 13. Testing and Reproducibility

Run the complete automated test suite:

```bash
python -m pytest tests/ -q
```

Validate the reference fixtures:

```bash
python scripts/validate_fixtures.py
```

Run the production benchmark:

```bash
python scripts/benchmark_production.py
```

Generate detailed benchmark results:

```bash
python scripts/benchmark_production.py --print-cases \
    --output docs/benchmark-results.json
```

Verified development results:

- 116 automated tests passed.
- 19 manual integration tests passed.
- 15 dedicated hardening tests passed.
- All 14 reference edge cases passed.
- Zero production-reference benchmark mismatches.

## 14. Complexity

Let N be the number of available onward services.

The core evaluator scans the onward services to identify
the earliest conservatively feasible backup.

Core evaluation time complexity: O(N).

Auxiliary space complexity: O(1), excluding input data,
observation storage and generated API responses.

The engine does not require model training, GPU resources
or external inference requests.

## 15. AWS Integration Handoff

The decision engine provides computed connection status,
margins, freshness information, backup recommendations
and withdrawal explanations.

The notification layer should consume these computed
decisions and maintain alert episode state.

Expected demonstration notification sequence:

| Time | Expected notification action |
|---|---|
| 17:35 | No notification |
| 17:46 | Begin watching |
| 17:47 | Risk heads-up |
| 17:49 | Combined escalation and backup change |

AWS integration responsibilities include:

- EventBridge scheduled monitoring.
- Dynamic alert policy.
- DynamoDB alert deduplication.
- SNS email delivery.
- Lambda and API Gateway deployment.
- CloudWatch monitoring.
- Deployed end-to-end verification.

Live AWS notification delivery and concurrent database
update safety require separate integration verification.

## 16. Limitations and Scope

- The current corridor and observations are synthetic.
- Transfer durations are configurable estimates.
- Ticket availability is not verified.
- The system does not automatically book replacement tickets.
- No nationwide railway routing is performed.
- No live railway or weather feed is integrated.
- Arrival intervals are not calibrated probability estimates.
- Benchmark results are limited to the supplied scenarios.
- Dynamic AWS alert generation and live delivery require
  separate integration verification.

## 17. Conclusion

WinterSafe demonstrates how interval-based reasoning,
observation freshness and platform-aware transfer modelling
can improve railway connection decisions.

The system prioritizes actionable early warnings,
conservative alternative selection and transparent
explanations over opaque predictions.