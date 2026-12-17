# WinterSafe AI · Fog Mode

**A train-transfer assistant that tells a rider when they need to arrive, which backup is still reachable, and when that backup stops being a good plan.**

> **Synthetic Data Disclosure:** The reference corridor (`Demo Junction`), train runs (`WS-101`, `WS-212`, `WS-218`, `WS-242`), timetable, disruption replay, and benchmark cases in `fixtures/v1/` are **synthetic** (dated `2026-12-20` IST). Every API response also carries `"is_synthetic": true`.

---

## Core Idea

During winter fog, a rider already on their first train does not just need raw arrival ETAs—they need to know whether they can physically cross platforms and board before an onward train departs:

- **Rider-specific arrival cut-off (`Dₗ − Tᵤ`):** Turns each onward departure into a concrete *"arrive at the junction by HH:MM"* deadline using platform-pair transfer bands (including boarding allowance) and optional extra walking time (`+5 min` on both ends).
- **Silence changes the decision visibly:** Observations older than `10 min` widen the conservative ETA bound by `+8 min`; observations older than `25 min` mark status unavailable rather than fabricating certainty.
- **Explicit backup withdrawal:** When a new ETA and platform change eat a backup's margin (e.g., `18:18` dropping from `+2 min` to `-6 min`), WinterSafe withdraws it, switches to `18:42`, and explains the exact shift (`+2 min` ETA + `+6 min` crossing).

---

## Repository Layout

```text
fixtures/v1/
  timetable.json            # Synthetic Dec 20, 2026 IST corridor (WS-101, WS-212, WS-218, WS-242)
  transfer_bands.json       # Platform-pair bands, freshness thresholds, and alert episode policy
  demo_replay.json          # Deterministic 4-checkpoint replay (17:35 -> 17:46 -> 17:47 -> 17:49)
  expected_outcomes.json    # Machine-checked expected decisions and alert transitions
  mock_api_responses.json   # Ready-to-import HTTP payloads for frontend & API integration
  edge_cases.json           # 14 Section-7 edge cases (cut-off equality, stale bounds, cancellation, etc.)
  benchmark_cases.json      # 14 independently labeled synthetic cases vs 10m point-ETA baseline
docs/
  api-contract.md           # Frozen v1 API schema, enums, DynamoDB rules, and edge-case spec
  data-source-decision.md   # Evaluation of NTES/CRIS vs synthetic fixture + manual feed
  aws-setup-and-runbook.md  # SAM ScheduleV2, DynamoDB conditional writes, SNS, CloudWatch runbook
  submission-checklist.md   # Dec 20 smoke test, disclosures, and 2:45 demo video shot list
scripts/
  validate_fixtures.py      # Zero-dependency validator, interval cross-check, and benchmark runner
  smoke_test_aws.py         # Deployed API Gateway smoke test for Dec 20 verification
tests/
  test_fixtures.py          # Fixture, replay, edge-case, and benchmark tests
  test_backend.py           # API, replay, bearer-auth, and monitor unit tests
backend/                    # API handlers, monitor Lambda, DynamoDB store, and replay adapters
web/                        # Mobile-first React + Vite frontend (Naitik)
template.yaml               # SAM infrastructure for API Gateway, Lambda, DynamoDB, SNS, and EventBridge
```

---

## Quickstart: Verify Fixtures & Run Synthetic Benchmark

Requires Python 3.12+ (standard library only):

```bash
python3 -m unittest discover -s tests -v
python3 scripts/validate_fixtures.py --print-benchmark
```

## Backend Implementation Status

The local Python backend implementation is complete for the frozen synthetic replay and API contract:

- API Gateway HTTP handler for trip creation, retrieval, replay advance, and rider observations
- Bearer-token authentication with the token hash stored in DynamoDB
- DynamoDB snapshot storage with conditional monotonicity checks
- Replay and manual-observation decision payloads
- EventBridge 1-minute monitor for `operator_replay` trips
- SNS claim-before-publish handling and delivery-state updates
- CloudWatch structured JSON logging for event correlation
- SAM template for API Gateway, Lambda, DynamoDB, SNS, EventBridge Scheduler, IAM, CORS, and outputs

AWS deployment is not complete until an AWS account and SAM CLI are available and `sam build && sam deploy --guided` succeeds.

Run the complete local test suite with:

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q backend scripts tests
```

### Synthetic Replay Benchmark Summary (14 Scripted Cases)

*Labeled replay results against scripted actual arrivals, platform walks, and departures:*

| System | Timely Warnings (of 10 disrupted) | Unnecessary Warnings (of 4 caught) | Workable Backups (of 10 disrupted) | Conservative Skips |
| --- | --- | --- | --- | --- |
| **WinterSafe (Interval + Staleness + Platform)** | **10 / 10** | 1 / 4 | **10 / 10** | 3 |
| **Baseline (Point ETA + Fixed 10m Walk)** | 2 / 10 | 0 / 4 | 6 / 10 | 0 |

Trade-offs observed in the synthetic replay: WinterSafe produced 1 early heads-up on a 13-minute telemetry pause where the train still arrived on time, and in 3 disrupted cases selected a later guaranteed train (`18:42`) over `18:18` because the conservative upper bound exceeded `18:18` even though the scripted rider's faster walk could have caught it.

---

## Team Ownership

- **Arnav:** Versioned timetable/replay fixtures, frozen contract, expected outcomes, edge-case & benchmark datasets, data-source decision, AWS setup notes, Dec 20 smoke test & submission coordination.
- **Saarang:** Pure Python decision engine (`backend/`), candidate re-evaluation, explanation generation, and engine unit tests.
- **Neev:** API Gateway + Lambda + DynamoDB + EventBridge Scheduler (`ScheduleV2`) + SNS + CloudWatch implementation and deployment.
- **Naitik:** Mobile-first React + Vite UI (`web/`) on AWS Amplify + final demo video.

## License

MIT — see [LICENSE](LICENSE).
