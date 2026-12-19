# Dec 20 Submission Checklist & Video Shot List

**Owners:** Arnav (smoke test, credits, disclosures, submission coordination) · Neev (AWS deployment) · Naitik (video recording)  
**Target Freeze:** 1:00 PM IST · **Video Done:** 4:00 PM IST · **Verify Links & Writeup:** 7:00 PM IST · **Submit:** 9:00 PM IST (3-hour buffer before midnight Dec 20 close).

---

## 1. Pre-Submission Verification

- [x] **Local backend implementation:** API handlers, replay, DynamoDB storage, monitor Lambda, SNS handling, and SAM template exist in the repository.
- [x] **Local backend tests:** `python3 -m unittest discover -s tests -v` passes.
- [x] **Fixture and benchmark validation:** `python3 scripts/validate_fixtures.py --print-benchmark` passes.
- [x] **AWS backend deployment:** SAM stack deployed in `ap-south-1`; API, Lambdas, DynamoDB, EventBridge Scheduler, and SNS topic are present.
- [x] **Backend API smoke tests:** Replay and manual modes pass against the deployed API.
- [x] **SNS confirmation:** Team inbox subscription is confirmed; direct test delivery is reported working.
- [ ] **Scheduled alert correlation:** Seed an `operator_replay`, verify an SNS alert arrives, and match its `event_id` to the CloudWatch log.

- [ ] **Full stack smoke test:** Verify Amplify + API Gateway + DynamoDB + EventBridge + SNS email end to end (`scripts/smoke_test_aws.py`).
- [x] **Benchmark & fixture tests pass** locally (`python3 -m unittest discover -s tests -v` and `python3 scripts/validate_fixtures.py --print-benchmark`).
- [ ] **AWS credits & cost sanity:** Check AWS Billing / Credits console; ensure no orphaned high-cost resources; confirm EventBridge schedule & DynamoDB on-demand are within free tier / credits.
- [ ] **Public GitHub repository:** Clean commit history, MIT `LICENSE`, complete `README.md`, no committed secrets/tokens/`.env`.
- [ ] **Signed-out YouTube video check:** Open the YouTube URL in an **incognito/signed-out** browser window; confirm duration is **under 3:00** and audio/text are legible on mobile & desktop.

---

## 2. Mandatory Disclosures (Include in README, UI, Writeup & Video)

1. **Synthetic Data Disclosure:** All station names (`Demo Junction`), train runs (`WS-101`, `WS-212`, `WS-218`, `WS-242`), timetables, and disruption replay observations are synthetic (`Dec 20, 2026 IST`).
2. **Benchmark Disclosure:** Reported metrics are **synthetic replay results** comparing WinterSafe against a 10-minute point-ETA baseline over 14 scripted cases, including explicit trade-offs (1 conservative false-alarm under 13-min telemetry silence; 3 conservative backup skips where a faster scripted walk could have caught an earlier train).
3. **AWS Services Actually Used:** List only services genuinely deployed and shown (AWS Amplify, Amazon API Gateway, AWS Lambda, Amazon DynamoDB, Amazon EventBridge Scheduler, Amazon SNS, Amazon CloudWatch).
4. **Source & License Credits:** MIT License (`LICENSE`); Indian Railways NTES / CRIS integration docs cited as reference context for why synthetic + manual feed was chosen.
5. **AI Tooling Used:** Disclose AI coding assistants used during development per Winter Hacks rules.

---

## 3. Demo Video Shot List (Target: 2:45)

| Time | Visual on Screen | Spoken / On-Screen Key Point |
| --- | --- | --- |
| **0:00–0:20** | Phone view: fog-delayed inbound `WS-101`, tight transfer at `Demo Junction` | Student is already on the first train in winter fog; timetable options don't show platform walk cut-offs. |
| **0:20–0:50** | Trip setup -> save -> reload `WS-212` (`18:12`), bold **17:56** arrival cut-off | `On track` with **4 min** conservative margin; Plan B (`18:18`) cut-off also visible; start labeled synthetic replay. |
| **0:50–1:20** | Synthetic clock `17:46` -> `17:47` (age 11m -> 12m, no update) | Silence widens ETA +8m -> `At risk`; second check triggers heads-up; prepare for **18:18** (`2 min` margin, `18:02` cut-off). |
| **1:20–1:55** | Clock `17:49`: new ETA `17:56–18:02`, Platform `2` -> `8` | Ready window `18:14–18:24`; **18:18 is explicitly withdrawn** (`-6 min` short) and replaced by **18:42** (`+18 min`, `18:20` cut-off) with the exact 2m+6m explanation. |
| **1:55–2:20** | Confirmed SNS email + CloudWatch Logs Insights row | Matching `event_id` links the EventBridge 1-minute scheduled Lambda run to the delivered SNS email. |
| **2:20–2:45** | Benchmark summary table + final rider action card | 10/10 timely warnings & 10/10 workable backups vs 2/10 & 6/10 for fixed 10m baseline (synthetic replay results, with trade-offs disclosed). |
