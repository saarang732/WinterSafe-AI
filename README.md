# RailMargin | Fog Mode

**Know when to arrive. Know which train you can still catch.
Know when your backup plan stops working.**

![Python](https://img.shields.io/badge/Python-3.12%2B-blue)
![AWS](https://img.shields.io/badge/AWS-Serverless-orange)
![Tests](https://img.shields.io/badge/Automated%20Tests-117%20Passed-brightgreen)
![HTTP Checks](https://img.shields.io/badge/HTTP%20Checks-67%20Passed-brightgreen)
![License](https://img.shields.io/badge/License-MIT-blue)
![Data](https://img.shields.io/badge/Dataset-Synthetic-yellow)

Built by **Team Prahar** for WeMakeDevs x AWS Winter Hacks 2026.

**[Live application](https://railmargin.amplify.app/)** · **[YouTube demo (2:58)](https://www.youtube.com/watch?v=iUvzryBqx5A)** · [Run locally](#run-the-frontend-locally) · [Benchmark results](#benchmark-results) · [AWS architecture](#system-architecture)

---

## Overview

Winter fog can disrupt railway journeys, leaving passengers
uncertain about whether they can catch their connecting trains.

A traditional arrival estimate does not answer several
important questions:

- Can I physically reach my connecting train before departure?
- What is the latest time I need to arrive at the junction?
- How does a platform change affect my connection?
- Which alternative train is still reachable?
- What happens when railway updates stop arriving?
- When should I abandon my previous backup plan?

**RailMargin transforms uncertain railway timing information
into actionable passenger decisions.**

Instead of relying on a single estimated arrival time,
RailMargin considers arrival uncertainty, observation freshness,
platform-dependent transfer durations and passenger walking
preferences to calculate connection feasibility.

> **Synthetic Data Disclosure:** All station names, train runs,
> timetables, disruption observations and benchmark scenarios
> used in this prototype are synthetic. The demonstration
> corridor is dated December 20, 2026 (IST). Trip decision
> responses explicitly identify the synthetic dataset.

---

![RailMargin application — journey planner with personalized arrival cutoff and connection margin](docs/assets/railmargin-home.png)

## Key Features

| Feature | Description |
|---|---|
| Interval-based reasoning | Evaluates arrival, transfer and departure uncertainty instead of relying on a single ETA. |
| Personalized arrival cutoff | Calculates the latest conservative arrival time for an onward connection. |
| Staleness-aware decisions | Increases uncertainty when observations become outdated. |
| Platform-aware transfers | Accounts for different platform crossing durations. |
| Extra walking time | Supports passengers who need additional transfer time. |
| Dynamic backup selection | Recommends the earliest timing-feasible alternative within the supported corridor. |
| Explainable backup withdrawal | Explains exactly why a previously recommended backup is no longer suitable. |
| Manual observations | Allows new ETA and platform observations to update decisions. |
| Deterministic replay | Reproduces a complete fog-disruption scenario. |
| Scheduled monitoring | Scheduled monitoring and SNS notifications for operator replay risk events. |

---

## Benchmark Results

RailMargin was evaluated against a simplified point-ETA
baseline using a fixed 10-minute transfer duration.

The synthetic benchmark contains:

- **14 independently labeled scenarios**
- **36 decision evaluations**
- **10 missed or cancelled original connections**
- **4 successfully caught original connections**

| Metric | RailMargin | Point-ETA Baseline |
|---|---:|---:|
| Timely warnings | **10/10** | 2/10 |
| Timely warning rate | **100%** | 20% |
| Workable backups | **10/10** | 6/10 |
| Workable backup rate | **100%** | 60% |
| Unnecessary final warnings | 1/4 | 0/4 |
| Conservative backup choices | 3/10 | 0/10 |

![Benchmark comparison](docs/assets/benchmark_performance.png)

### Results

Within the synthetic benchmark, RailMargin achieved:

- An 80-percentage-point improvement in timely warning rate.
- A 40-percentage-point improvement in workable backup rate.
- Zero mismatches between production and reference decisions
  across all 36 evaluations.

### Trade-offs

RailMargin deliberately prioritizes conservative connection
feasibility.

This resulted in one unnecessary final warning among four
caught connections and three conservative backup choices
among ten disrupted connections.

![Benchmark trade-offs](docs/assets/benchmark_tradeoffs.png)

These results are synthetic replay measurements, not
real-world railway prediction accuracy.

Read the complete [Technical Evaluation](docs/evaluation.md)
for methodology, results, trade-offs and reproducibility.

---

## Demonstration: A Fog-Disrupted Journey

A passenger traveling on inbound train WS-101 needs to
transfer at Demo Junction.

### Available onward services

| Train | Departure | Role |
|---|---|---|
| WS-212 | 18:12 | Original connection |
| WS-218 | 18:18 | First backup |
| WS-242 | 18:42 | Later backup |

All times are in IST.

### Checkpoint 1: 17:35 - On Track

The inbound train is expected to arrive between
17:48 and 17:52 at Platform 2.

- Transfer duration: 12-16 minutes.
- Boarding-ready window: 18:00-18:08.
- Original departure: 18:12.
- Personalized arrival cutoff: 17:56.
- Conservative connection margin: +4 minutes.

The original connection remains feasible under the
estimated timing bounds.

### Checkpoint 2: 17:46 - At Risk

No new observation has arrived for 11 minutes.

RailMargin widens the upper ETA bound by eight minutes.

- Effective arrival interval: 17:48-18:00.
- Boarding-ready window: 18:00-18:16.
- Original connection margin: -4 minutes.
- Recommended backup: WS-218 at 18:18.
- Backup margin: +2 minutes.

The original connection is now at risk even though
the raw ETA observation has not changed.

### Checkpoint 3: 17:47 - Persistent Risk

A second consecutive risk evaluation confirms
continued uncertainty.

WS-218 remains timing-feasible with a two-minute
conservative margin.

The monitoring policy issues a heads-up
after consecutive qualifying risk checks.

### Checkpoint 4: 17:49 - Backup Withdrawal

A fresh observation changes the estimated arrival
to 17:56-18:02 and the inbound platform to Platform 8.

- Transfer duration increases to 18-22 minutes.
- Boarding-ready window becomes 18:14-18:24.
- Original connection margin becomes -12 minutes.
- WS-218 margin becomes -6 minutes.
- WS-242 becomes the recommended replacement.
- Replacement margin: +18 minutes.
- Replacement arrival cutoff: 18:20.

![Connection margin timeline](docs/assets/connection_margin.png)

---

## Explainable Backup Withdrawal

RailMargin does not simply replace one train
recommendation with another.

It explains the change using the underlying
decision components.

| Component | Margin impact |
|---|---:|
| Previous WS-218 margin | +2 min |
| Later estimated arrival | -2 min |
| Longer platform transfer | -6 min |
| Updated WS-218 margin | -6 min |
| Replacement WS-242 margin | +18 min |

![Backup withdrawal](docs/assets/backup_withdrawal.png)

The passenger can understand that the latest estimated
arrival moved two minutes later and the longest estimated
transfer increased by six minutes.

Together, these changes removed eight minutes from
the previous backup's conservative margin.

RailMargin withdraws the earlier backup and recommends
a later timing-feasible alternative.

Ticket and seat availability are not verified.

---

## Decision Engine

### 1. Interval-Based Reasoning

Let:

- `A_min`, `A_max`: Estimated arrival interval.
- `T_min`, `T_max`: Estimated transfer interval.
- `D_min`, `D_max`: Estimated departure interval.

The passenger's boarding-ready interval is:

```text
R_min = A_min + T_min
R_max = A_max + T_max
```

The conservative connection margin is:

```text
Margin = D_min - R_max
```

The personalized arrival cutoff is:

```text
Arrival cutoff = D_min - T_max
```

### Connection Classification

| Status | Condition |
|---|---|
| ON_TRACK | Latest readiness is no later than earliest departure. |
| AT_RISK | Timing intervals overlap or available evidence does not justify a stronger classification. |
| LIKELY_MISS | Earliest readiness exceeds latest departure, with credible timing evidence. |
| STATUS_UNAVAILABLE | Insufficient credible timing information. |

Cancellation and actual departure states receive
separate handling.

![Passenger readiness intervals](docs/assets/readiness_windows.png)

### 2. Observation Freshness

| Observation age | Treatment |
|---|---|
| 0-10 minutes | Fresh observation |
| More than 10, up to 25 minutes | Widen upper ETA bound by 8 minutes |
| More than 25 minutes | Status unavailable |

The widening is applied once to the raw observation,
rather than repeatedly accumulating uncertainty
at every monitoring checkpoint.

### 3. Transfer Estimation

| Platform relationship | Transfer duration |
|---|---:|
| Same platform | 6-9 min |
| Nearby platforms | 12-16 min |
| Longer crossing | 18-22 min |
| Unknown platform | 16-24 min |

Extra walking time adds five minutes to both
transfer bounds.

Transfer durations include a boarding allowance.

### 4. Backup Selection

The decision engine:

1. Filters services by the supported interchange and destination.
2. Excludes the original connection.
3. Excludes cancelled and elapsed services.
4. Recalculates transfer feasibility for each candidate.
5. Selects the earliest candidate satisfying conservative
   timing feasibility.
6. Re-evaluates previous recommendations when observations change.
7. Explains backup withdrawal and replacement decisions.

If credible timing information is unavailable,
the system avoids presenting an unverified candidate
as a confirmed feasible connection.

For implementation details, see the
[Decision Engine Documentation](docs/decision-engine.md).

---

## System Architecture

RailMargin uses an AWS serverless architecture.

```mermaid
flowchart TD
    U[Passenger] --> F[React and Vite on AWS Amplify]
    F --> A[Amazon API Gateway]
    A --> L[AWS Lambda API Handler]
    L --> B[Shared Decision Builder]
    B --> E[RailMargin Decision Engine]

    E --> FR[Freshness Analysis]
    E --> TR[Transfer Estimation]
    E --> BS[Backup Selection]

    L <--> D[(Amazon DynamoDB)]

    S[Amazon EventBridge Scheduler] --> M[Monitoring Lambda]
    M <--> D
    M --> B
    M --> N[Amazon SNS]
    N --> P[Passenger Email]

    L --> C[Amazon CloudWatch]
    M --> C
```

### AWS Service Responsibilities

| Service | Purpose |
|---|---|
| AWS Amplify | Hosts the React and Vite frontend; the frontend calls the deployed HTTP API. |
| Amazon API Gateway | HTTP API endpoints. |
| AWS Lambda | Trip processing, decision evaluation and monitoring. |
| Amazon DynamoDB | Trip state, observation snapshots and alert records. |
| Amazon EventBridge Scheduler | Periodic monitoring invocations. |
| Amazon SNS | Passenger email notifications. |
| Amazon CloudWatch | Structured logs and event correlation. |
| AWS SAM | Infrastructure definition and deployment. |

### Deployment Status

The backend stack was deployed to `ap-south-1` on
December 19, 2026 using AWS SAM:

- **Frontend:** [railmargin.amplify.app](https://railmargin.amplify.app/) (AWS Amplify Hosting)
- **Stack:** `wintersafe-ai-fog-mode`
- **API base URL:** <https://vs04la5ze9.execute-api.ap-south-1.amazonaws.com>
- **Deployed:** API Gateway HTTP API, Python 3.12 API and monitor Lambdas,
  DynamoDB, EventBridge Scheduler, SNS topic and CloudWatch logs
- **Verified:** SAM lint/build, replay and manual API smoke tests, duplicate
  observation rejection, and a successful monitor Lambda invocation

The SNS topic has a confirmed team email subscription. A scheduled
`operator_replay` reached its final checkpoint, both application alerts were
published, and their `event_id` values matched the monitor's CloudWatch logs.
SNS CloudWatch metrics also recorded notification delivery. The EventBridge
schedule remains enabled, and the React + Vite frontend (`web/`) is hosted on AWS Amplify
and connects directly to the deployed API
(with local `:8000` and offline mock modes also supported).

---

## Technology Stack

| Layer | Technology |
|---|---|
| Decision engine | Python |
| API implementation | Python Lambda handlers |
| Frontend | React 19, TypeScript, Vite |
| Cloud infrastructure | AWS SAM |
| Database | Amazon DynamoDB |
| Scheduling | Amazon EventBridge Scheduler |
| Notifications | Amazon SNS |
| Monitoring | Amazon CloudWatch |
| Local storage | In-memory store |
| Testing | Pytest, unittest |
| Visualization | Matplotlib, NumPy |
| Version control | Git, GitHub |

The decision engine is deterministic and heuristic-based.
It does not require a trained machine-learning model
or an external generative AI service at runtime.

---

## Repository Structure

```text
WinterSafe-AI/
|
|-- backend/
|   |-- app.py
|   |-- decision_engine.py
|   |-- decision_builder.py
|   |-- monitor.py
|   |-- replay.py
|   |-- store.py
|
|-- fixtures/
|   `-- v1/
|       |-- timetable.json
|       |-- transfer_bands.json
|       |-- demo_replay.json
|       |-- expected_outcomes.json
|       |-- mock_api_responses.json
|       |-- edge_cases.json
|       `-- benchmark_cases.json
|
|-- scripts/
|   |-- local_api_server.py
|   |-- acceptance_test.py
|   |-- smoke_test_aws.py
|   |-- validate_fixtures.py
|   |-- benchmark_production.py
|   `-- generate_benchmark_charts.py
|
|-- tests/
|   |-- test_backend.py
|   |-- test_decision_engine.py
|   |-- test_decision_builder.py
|   |-- test_engine_hardening.py
|   |-- test_fixtures.py
|   |-- test_manual_integration.py
|   |-- test_replay_integration.py
|   `-- test_production_benchmark.py
|
|-- docs/
|   |-- assets/
|   |-- api-contract.md
|   |-- decision-engine.md
|   |-- evaluation.md
|   |-- benchmark-results.json
|   |-- data-source-decision.md
|   |-- aws-setup-and-runbook.md
|   `-- submission-checklist.md
|
|-- web/
|   |-- src/
|   |   |-- api/client.ts
|   |   |-- components/
|   |   |-- data/corridor.ts
|   |   |-- utils/time.ts
|   |   |-- App.tsx
|   |   `-- styles.css
|   |-- index.html
|   `-- package.json
|
|-- amplify.yml
|-- template.yaml
|-- README.md
`-- LICENSE
```

---

## Getting Started

### Prerequisites

- Python 3.12 or newer.
- Node.js 20.19+ or 22.12+ and npm for the frontend.
- Git.
- Python virtual environment.
- AWS credentials and SAM CLI only for cloud deployment.

The local decision engine and HTTP API do not require
AWS credentials.

### 1. Clone the Repository

```bash
git clone https://github.com/saarang732/WinterSafe-AI.git
cd WinterSafe-AI
```

### 2. Create a Virtual Environment

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

Linux or macOS:

```bash
source .venv/bin/activate
```

### 3. Install Development Dependencies

```bash
python -m pip install pytest boto3 matplotlib
```

### 4. Run Automated Tests

```bash
python -m pytest tests/ -q
```

Verified local result at the evaluation checkpoint:

```text
117 passed
```

### 5. Start the Local HTTP API

```bash
python -m scripts.local_api_server
```

Default API address:

```text
http://127.0.0.1:8000
```

The local server uses the production API handler with
an in-memory storage adapter.

Data is not retained after the local server stops.

### 6. Run HTTP Acceptance Tests

Open a second terminal with the virtual environment active.

```bash
python scripts/acceptance_test.py
```

Verified local result:

```text
Passed: 67
Failed: 0
Total:  67

[PASS] All HTTP acceptance checks passed.
```

### 7. Run Replay and Manual Smoke Tests

```bash
python scripts/smoke_test_aws.py --base-url http://127.0.0.1:8000 --mode replay
```

```bash
python scripts/smoke_test_aws.py --base-url http://127.0.0.1:8000 --mode manual
```

---

## API Overview

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/trips` | Create a passenger trip. |
| GET | `/trips/{trip_id}` | Retrieve the current trip decision. |
| POST | `/trips/{trip_id}/updates` | Submit a new observation. |
| POST | `/trips/{trip_id}/replay/advance` | Advance the deterministic replay. |

Trip-specific endpoints require bearer-token authorization.

The API supports:

- `replay`: Deterministic passenger demonstration.
- `manual`: Rider-provided observations.
- `operator_replay`: Scheduled monitoring demonstration.

The complete request and response schema is documented
in the [API Contract](docs/api-contract.md).

---

## Reproduce the Benchmark

Run the fixture validator:

```bash
python scripts/validate_fixtures.py
```

Run the production benchmark:

```bash
python scripts/benchmark_production.py
```

Generate the evaluation charts:

```bash
python scripts/generate_benchmark_charts.py
```

Benchmark results are available in:

```text
docs/benchmark-results.json
```

Generated charts are available in:

```text
docs/assets/
```

---

## Testing and Verification

| Verification | Recorded result |
|---|---:|
| Automated tests | 117/117 passed (116 backend + offline replay parity) |
| Local HTTP acceptance checks | 67/67 passed |
| Reference edge cases | 14/14 passed |
| Production/reference evaluations | 36/36 matched |
| Benchmark mismatches | 0 |
| Replay smoke test | Passed |
| Manual smoke test | Passed |
| Python compilation | Passed |

The test suite covers:

- Connection status classification.
- Observation freshness boundaries.
- Transfer duration calculation.
- Extra walking time preferences.
- Backup selection and withdrawal.
- Cancellation and actual arrival handling.
- Duplicate and out-of-order observations.
- Replay progression.
- Manual observation integration.
- API authentication and validation.
- Local decision retrieval.
- Production/reference benchmark consistency.

These results establish implementation consistency
for the tested scenarios.

The backend has been deployed and all 67 HTTP acceptance checks plus replay/manual
API smoke tests passed against AWS. A scheduled operator replay published SNS alerts
with matching CloudWatch event IDs. The mobile-first React + Vite frontend in `web/`
is production-built and hosted on AWS Amplify; `amplify.yml` supports repeatable builds.

### Run the Frontend Locally

```bash
cd web
npm ci
npm run dev
```

Open `http://localhost:5173`. Use the header switcher to target **AWS Live**, **Local :8000**, or **Offline Mock**.

---

## AWS Deployment

The repository includes an AWS SAM infrastructure
template for the backend.

With valid AWS credentials and AWS SAM CLI configured:

```bash
sam build --template-file template.yaml
sam deploy --guided
```

Refer to the
[AWS Setup and Runbook](docs/aws-setup-and-runbook.md)
for configuration, deployment parameters, notification
setup and operational verification.

The deployed API can be checked with:

```bash
python scripts/smoke_test_aws.py --base-url "https://vs04la5ze9.execute-api.ap-south-1.amazonaws.com" --mode replay
```

Before claiming successful cloud integration, verify:

- API Gateway endpoint availability.
- DynamoDB trip and observation storage.
- Scheduled monitoring invocations.
- Confirmed SNS email subscription.
- Actual notification delivery.
- Duplicate notification prevention.
- CloudWatch event correlation.
- Frontend connectivity.

Never commit AWS credentials, trip tokens,
environment secrets or private notification addresses.

---

## Limitations

RailMargin is a focused hackathon prototype.

- The railway corridor and observations are synthetic.
- The benchmark contains a limited number of scenarios.
- Transfer durations and freshness thresholds are heuristics.
- Timing intervals are not calibrated probability distributions.
- Live railway data integration is outside the current scope.
- Conservative decisions may produce unnecessary warnings.
- Some passengers may be able to catch earlier trains
  than the conservative recommendation suggests.
- Ticket and seat availability are not verified.
- Timing feasibility does not guarantee successful boarding.
- The prototype focuses on one interchange rather than
  nationwide multi-leg route optimization.

Future real-world evaluation would require actual
railway observations, measured station transfer durations
and calibration of uncertainty thresholds.

---

## Documentation

| Document | Description |
|---|---|
| [Technical Evaluation](docs/evaluation.md) | Benchmark methodology, results and limitations. |
| [Decision Engine](docs/decision-engine.md) | Algorithm design, interfaces and implementation. |
| [API Contract](docs/api-contract.md) | Request and response schemas. |
| [Data Source Decision](docs/data-source-decision.md) | Railway data source evaluation and prototype scope. |
| [AWS Setup](docs/aws-setup-and-runbook.md) | Infrastructure and deployment runbook. |
| [Submission Checklist](docs/submission-checklist.md) | Final verification and demonstration plan. |

---

## Team Prahar

| Team Member | Contributions |
|---|---|
| Saarang Agarwal | Decision engine, interval algorithms, freshness analysis, candidate re-evaluation, explanation generation, shared decision builder, API integration, algorithm hardening, production benchmark, HTTP acceptance testing and technical evaluation. |
| Neev Rathod | Backend API, DynamoDB storage, AWS Lambda, EventBridge Scheduler, SNS notifications, CloudWatch and cloud deployment. |
| Naitik | Mobile-first React and Vite frontend, passenger experience, frontend integration and demonstration video. |
| Arnav | Versioned fixtures, synthetic timetable, replay scenarios, API contract, reference outcomes, benchmark datasets, AWS setup documentation and submission coordination. |

---

## Data, Credits and AI Tooling

All demonstration data is synthetic and is maintained
under `fixtures/v1/`.

Indian Railways NTES and CRIS were considered as
reference context during data-source evaluation.
The prototype does not claim an official railway
data integration or affiliation.

ChatGPT was used as an AI-assisted development tool
for algorithm development, debugging, testing and
documentation.

The final demo uses Kokoro neural text-to-speech via `kokoro-js` for narration.
Additional AI development tools used by team members should be disclosed in the final submission.

---

## License

This project is released under the MIT License.

See [LICENSE](LICENSE) for details.

---

**RailMargin - Turning uncertain railway timings
into actionable passenger decisions.**
## Final frontend release & recording

The final interface uses an open, editorial departure-board layout, signed margins,
a point-ETA baseline comparison, an explainable backup withdrawal, a session decision
history, downloadable JSON decision/API audit files, and a case-by-case benchmark
evidence table. AWS cloud execution is the default; offline synthetic replay is available if the API fails; offline snapshots are generated from the same Python production engine
across all six corridor/pace configurations. The offline mode does not pretend to send requests or SNS alerts.

### One-command frontend deployment (existing backend)

The production frontend can be deployed using a configured AWS CLI profile
with permission to read the existing CloudFormation stack and manage Amplify Hosting.
The script validates fixtures, regenerates offline decisions, builds the frontend,
uploads a ZIP to Amplify and polls until the deployment finishes.

```bash
# Existing manually deployed Amplify app (recommended for updates)
AWS_PROFILE=wintersafe AMPLIFY_APP_ID=YOUR_APP_ID ./scripts/deploy_frontend.sh

# Explicitly create a new manual hosting app (first time only)
AWS_PROFILE=wintersafe CREATE_AMPLIFY_APP=1 ./scripts/deploy_frontend.sh
```

Use `VITE_API_BASE_URL=https://YOUR_API` to override the stack output, or
`WINTERSAFE_STACK` / `AWS_REGION` to change the stack/region. Save the printed
app ID for subsequent deployments. Manual deployments require an Amplify app
not connected to a Git repository. If using Git-connected Amplify instead,
configure the monorepo app root as `web` and the API environment variable, then
use the included `amplify.yml` for automated builds on push.
See [AWS CLI manual deployment](https://docs.aws.amazon.com/cli/latest/reference/amplify/create-deployment.html).
Backend deployment and alert monitoring instructions are in [AWS runbook](docs/aws-setup-and-runbook.md).
Once deployed, validate the public frontend and restrict CORS to the exact hosting
origin via the existing SAM template (preserve the team email parameter).

### Local frontend

```bash
cd web
npm ci
npm run dev
```

If the AWS API cannot be reached, choose **Use offline replay instead** in the error message to run the four-checkpoint demonstration.

### Reproducibility and video

```bash
python3 -m scripts.build_offline_replay
python3 -m pytest -q
python3 scripts/validate_fixtures.py --print-benchmark
cd web && npm run build
```

See the [final recording script](docs/video-recording-script.md) for the exact narration,
screen actions, evidence checklist and honest fallback if AWS is unavailable.
