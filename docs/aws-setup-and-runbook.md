# AWS Setup Notes, Deployment Checklist & Operator Runbook

**Owners:** Arnav (setup notes & Dec 20 smoke test) · Neev (backend deploy & SNS confirmation before Dec 18)  
**Target Region:** `ap-south-1` (Mumbai, closest to IST demo users) — or your team's active AWS Winter Hacks region with available credits.

**Implementation Status:** Backend code and `template.yaml` are complete locally. Deployment requires valid AWS credentials, the AWS SAM CLI, and an SNS-confirmed team inbox.

---

## 1. AWS Architecture Summary (Minimal, Zero-Bloat MVP)

| AWS Service | Role in WinterSafe Fog Mode | Key Configuration |
| --- | --- | --- |
| **AWS Amplify Hosting** | Host React + Vite mobile web UI (`web/`) | `VITE_API_BASE_URL` pointing to API Gateway HTTP API |
| **Amazon API Gateway (HTTP API)** | Public endpoints (`POST /trips`, `GET /trips/{id}`, `POST /trips/{id}/updates`, `POST /trips/{id}/replay/advance`) | CORS enabled for Amplify origin + `http://localhost:5173` |
| **AWS Lambda (Python 3.12)** | API handler + scheduled monitor calling the shared pure decision module | Structured JSON logs (`event_id`, `trip_id`, `replay_step`, `decision`, `backup`, `delivery_state`) |
| **Amazon DynamoDB** | Trips, latest snapshots by `(trip_id, run_id, stop_id)`, evaluated decisions, risk episodes, alert intents | On-demand (`PAY_PER_REQUEST`); conditional writes for snapshots & alert deduplication |
| **Amazon EventBridge Scheduler** | Trigger monitoring Lambda every 1 minute (`rate(1 minute)`) via SAM `ScheduleV2` | Evaluates active `operator_replay` / `manual` pilot trips; public `"replay"` stays in-app only |
| **Amazon SNS (Email)** | Deliver private demo alert email to one pre-confirmed team inbox | Subscribe team email -> **click Confirm Subscription link before Dec 18** |
| **Amazon CloudWatch Logs** | Prove EventBridge -> Lambda -> SNS correlation in the demo video | Use Logs Insights query below during video recording |

---

## 2. Pre-Dec 18 Gate (Neev + Arnav to Confirm Tonight)

- [ ] **AWS Account & Credits:** Confirm active AWS account, region (`ap-south-1` or agreed region), and hackathon credit balance / billing alarm.
- [ ] **IAM & SAM CLI Access:** Confirm Neev can run `sam build && sam deploy --guided` (or equivalent IaC/CLI deploy) without permission errors.
- [ ] **SNS Email Topic & Confirmation:**
  1. Create SNS topic `wintersafe-fog-alerts`.
  2. Subscribe the designated team inbox (`--protocol email`).
  3. **Open the inbox and click `Confirm subscription`** so status changes from `PendingConfirmation` to a confirmed Subscription ARN.
  4. Send one manual test publish (`aws sns publish`) and confirm arrival in the inbox (check Spam/Promotions and move to Primary).

After installing the SAM CLI and configuring valid AWS credentials:

```bash
sam build --template-file template.yaml
sam deploy --guided --template-file template.yaml
```

Use the deployed stack outputs to configure:

- API base URL for `scripts/smoke_test_aws.py`
- DynamoDB table name
- SNS topic ARN

---

## 3. DynamoDB Conditional Write Patterns

### A. Snapshot Monotonicity (`(run_id, stop_id)`)
Store latest snapshot per `(trip_id, run_id, stop_id)` with `observed_at` in ISO-8601 UTC/IST (note: `+05:30` strings in the same timezone sort lexicographically, or store `observed_at_epoch_ms` integer for safe numeric comparison):
- `ConditionExpression`: `attribute_not_exists(sk) OR observed_at_epoch_ms < :new_epoch_ms`
- On `ConditionalCheckFailedException`: return HTTP `409 Conflict` (`stale_or_duplicate_observation`).

### B. Alert Intent Deduplication (Claim Before Publish)
Before calling `sns.publish(...)`, claim the alert intent in DynamoDB:
- Key: `pk = TRIP#<trip_id>`, `sk = ALERT#<episode_id>#<trigger_type>#<transition_seq>`
- Initial `delivery_state = "claimed"`, `event_id = <lambda_request_id>`
- `ConditionExpression`: `attribute_not_exists(sk)`
- **Only if the conditional put succeeds:** call `sns.publish(...)`:
  - On success: update item `delivery_state = "published"`, `sns_message_id = resp["MessageId"]`.
  - On retryable SNS failure (e.g. `Throttling` / `InternalError`): retry up to 2–3 times with short backoff; if still failing, update `delivery_state = "failed"`.
  - On timeout / uncertain network outcome: update `delivery_state = "uncertain"` for operator inspection (do **not** silently discard).

---

## 4. SAM `ScheduleV2` Snippet for EventBridge Scheduler

Reference configuration for Neev's `template.yaml`:

```yaml
MonitorFunction:
  Type: AWS::Serverless::Function
  Properties:
    Runtime: python3.12
    Handler: monitor.handler
    Timeout: 15
    Environment:
      Variables:
        TABLE_NAME: !Ref WinterSafeTable
        ALERT_TOPIC_ARN: !Ref FogAlertTopic
    Policies:
      - DynamoDBCrudPolicy:
          TableName: !Ref WinterSafeTable
      - SNSPublishMessagePolicy:
          TopicName: !GetAtt FogAlertTopic.TopicName
    Events:
      EveryMinuteMonitor:
        Type: ScheduleV2
        Properties:
          ScheduleExpression: rate(1 minute)
          FlexibleTimeWindow:
            Mode: "OFF"
          Description: "WinterSafe Fog Mode 1-minute connection monitor"
```

> **Note for Demo Replay:** Seed one private trip with `mode: "operator_replay"`. On each 1-minute EventBridge invocation, the monitor advances that seeded trip through `frame_1` -> `frame_2a (17:46)` -> `frame_2b (17:47, heads-up)` -> `frame_3 (17:49, escalation + 18:18->18:42 backup switch + SNS email)`, and exposes a reset endpoint/CLI action so Naitik can rerun it cleanly on Dec 19.

---

## 5. CloudWatch Logs Insights Query (for Demo Video `1:55–2:20`)

Ensure the monitoring Lambda logs one JSON line per evaluation containing `event_id`, `trip_id`, `replay_step`, `decision_status`, `recommended_backup`, `alert_id`, and `delivery_state`.

```sql
fields @timestamp, event_id, trip_id, replay_step, decision_status, recommended_backup, alert_id, delivery_state
| filter ispresent(event_id)
| sort @timestamp desc
| limit 25
```

Match the `event_id` shown in the delivered SNS email body/subject against the CloudWatch Logs row to prove end-to-end EventBridge -> Lambda -> SNS traceability.

---

## 6. Dec 20 Smoke Test Procedure (Arnav)

1. Run local fixture & benchmark verification:
   ```bash
   python3 -m unittest discover -s tests -v
   python3 scripts/validate_fixtures.py --print-benchmark
   ```
2. Run API smoke test against deployed API Gateway URL:
   ```bash
   python3 scripts/smoke_test_aws.py --base-url https://<api-id>.execute-api.<region>.amazonaws.com --mode replay
   ```
3. Trigger/reset the `operator_replay` trip, wait 4–5 minutes for EventBridge 1-minute ticks, and confirm:
   - Email arrives in the pre-confirmed inbox for `frame_3` (`18:18` withdrawn -> `18:42`).
   - CloudWatch Logs Insights shows matching `event_id` and `delivery_state = "published"`.
