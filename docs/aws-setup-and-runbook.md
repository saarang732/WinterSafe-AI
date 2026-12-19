# AWS Setup Notes, Deployment Checklist & Operator Runbook

**Owners:** Arnav (setup notes & Dec 20 smoke test) · Neev (backend deployment and SNS setup)
**Target Region:** `ap-south-1` (Mumbai, closest to IST demo users) — or your team's active AWS Winter Hacks region with available credits.

**Deployment Status:** Stack `wintersafe-ai-fog-mode` is deployed in `ap-south-1`. API base URL: <https://vs04la5ze9.execute-api.ap-south-1.amazonaws.com>. Replay/manual API tests passed. The SNS team inbox subscription is confirmed, and the team reports direct email delivery works. The enabled monitor has had 60 invocations per hour and zero errors in the latest two hours checked. No operator replay is currently seeded, so scheduled alert delivery and event-ID correlation remain to be verified. Amplify hosting is not part of this backend stack.

---

## 1. AWS Architecture Summary (Minimal, Zero-Bloat MVP)

| AWS Service | Role in WinterSafe Fog Mode | Key Configuration |
| --- | --- | --- |
| **AWS Amplify Hosting** | Host React + Vite mobile web UI (`web/`) | `VITE_API_BASE_URL` pointing to API Gateway HTTP API |
| **Amazon API Gateway (HTTP API)** | Public endpoints (`POST /trips`, `GET /trips/{id}`, `POST /trips/{id}/updates`, `POST /trips/{id}/replay/advance`) | CORS uses `AmplifyOrigin` (currently wildcard) and `http://localhost:5173` |
| **AWS Lambda (Python 3.12)** | API handler + scheduled monitor calling the shared pure decision module | Structured JSON logs (`event_id`, `trip_id`, `replay_step`, `decision`, `backup`, `delivery_state`) |
| **Amazon DynamoDB** | Trips, latest snapshots by `(trip_id, run_id, stop_id)`, evaluated decisions, risk episodes, alert intents | On-demand (`PAY_PER_REQUEST`); conditional writes for snapshots & alert deduplication |
| **Amazon EventBridge Scheduler** | Trigger monitoring Lambda every 1 minute (`rate(1 minute)`) via SAM `ScheduleV2` | Evaluates active `operator_replay` pilot trips; public `"replay"` stays in-app only |
| **Amazon SNS (Email)** | Deliver private demo alert email to the confirmed team inbox | Subscription confirmed; direct test email reported working |
| **Amazon CloudWatch Logs** | Prove EventBridge -> Lambda -> SNS correlation in the demo video | Use Logs Insights query below during video recording |

---

## 2. Deployment Record & Remaining Setup

- [x] AWS identity and deployment permissions verified.
- [x] SAM CLI installed; template lint and build passed.
- [x] Stack deployed with API Gateway, Lambda, DynamoDB, EventBridge Scheduler, SNS topic, and generated IAM roles.
- [x] Replay and manual HTTP smoke tests passed; stale/duplicate observation returned HTTP 409.
- [x] Monitor Lambda invoked successfully; EventBridge schedule is enabled at `rate(1 minute)`.
- [x] Team inbox configured and SNS subscription confirmed; direct test email reported working.
- [x] EventBridge monitor invocations observed (60/hour, zero Lambda errors in the latest two hours checked).
- [ ] Check AWS credits and billing alarm.
- [ ] Create an `operator_replay` trip and verify its scheduled SNS alert arrives with the matching `event_id` in CloudWatch.
- [ ] Replace the wildcard `AmplifyOrigin` with the deployed Amplify origin once Naitik's frontend is ready.

```bash
sam build --template-file template.yaml
sam deploy --template-file .aws-sam/build/template.yaml --stack-name wintersafe-ai-fog-mode --region ap-south-1 --profile wintersafe --resolve-s3 --capabilities CAPABILITY_IAM
```

To configure the inbox and frontend origin later, deploy again with:

```bash
sam deploy --template-file .aws-sam/build/template.yaml --stack-name wintersafe-ai-fog-mode --region ap-south-1 --profile wintersafe --resolve-s3 --capabilities CAPABILITY_IAM --parameter-overrides TeamEmail=TEAM_INBOX AmplifyOrigin=AMPLIFY_ORIGIN
```

Open the SNS confirmation email and approve the subscription before expecting notification delivery. Current stack outputs are the API URL above, table `wintersafe-ai-fog-mode-WinterSafeTable-AOY5ZEL2DTB5`, and topic `wintersafe-fog-alerts` in `ap-south-1`.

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
    Handler: backend.monitor.handler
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

> **Note for Demo Replay:** Create one private trip with `mode: "operator_replay"`. On each 1-minute EventBridge invocation, the monitor advances it through the replay checkpoints. The deployed API currently has no dedicated reset endpoint or seed/reset CLI; create a new operator replay trip for another run. The inbox is confirmed, but the scheduled alert path and matching CloudWatch `event_id` still need verification.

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
