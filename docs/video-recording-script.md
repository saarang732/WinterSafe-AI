# RailMargin — final demo recording
**Team Prahar · AWS Winter Hacks 2026 · Target 2:45–2:50 (strictly below 3:00)**

Record the deployed frontend at 1440 × 900, browser zoom 90–100%, hide unrelated tabs, notifications, IDs/tokens and personal email addresses. Use the standard pace, WS-101 → WS-212. Say “synthetic” out loud; do not claim access to live railway telemetry.

## Before pressing record
1. Run the production build and deploy Amplify using the steps in README. Open the public URL in an incognito window, and confirm the four replay checkpoints work.
2. Have two separate tabs ready: the frontend and the **actual** team inbox/CloudWatch matching event evidence from an operator replay. Do not show a simulated email or call in-app replay alerts real emails.
3. In case the cloud is temporarily unreachable, use **Use offline replay instead** if the API request fails. Clearly say these are precomputed outputs of the Python engine; omit any claim that this browser run called AWS. Only show previously captured genuine AWS evidence.
4. Start on Plan a trip. Practice clicking through the four checkpoints and opening Alerts, API Trace, and Evidence. Close private/sensitive details. Do not show bearer tokens.

## Recording timeline and spoken script

| Time | Screen actions |
|---|---|
| 0:00–0:20 | Start on the home screen; show headline and example cutoff, then click Run the fog scenario. |
| 0:20–0:46 | First checkpoint. Point at the 17:56 cutoff, +4 margin, ready interval, platform crossing, and baseline comparison. |
| 0:46–1:10 | Next → 17:46. Highlight the unchanged raw ETA, +8 widening, −4 signed margin, WS-218. |
| 1:10–1:22 | Next → 17:47. Open Alerts and show the in-app heads-up. |
| 1:22–1:51 | Next → 17:49. Show withdrawal of WS-218, WS-242, the reason and +18 margin; scroll to the schematic if necessary. |
| 1:51–2:12 | Show decision history, Export decision audit, API Trace; cut to the genuine scheduled email and matching CloudWatch event ID if available. |
| 2:12–2:35 | Evidence tab: compare the benchmark bars and show the disclosed trade-offs and case table. |
| 2:35–2:48 | Custom journey tab with editable times and modeled weather, then finish on the home screen and team name. |

### Exact narration (approximately 340 words, read naturally)

**0:00** — “A fog delay doesn’t just make your train late. It can make the next train impossible to reach, even when the timetable says the connection works. RailMargin answers a different question: which train can I physically reach, given the uncertainty?”

**0:20** — “Here’s a synthetic winter journey. Our onward train leaves at 18:12. Instead of a single ETA, the engine combines an arrival interval with the platform transfer interval. The passenger needs to arrive by 17:56. Their latest boarding-ready time is 18:08, leaving four minutes of conservative margin.”

**0:46** — “Now eleven minutes pass without a new report. A traditional point ETA still looks fine. RailMargin expands the late arrival bound by eight minutes. The margin becomes negative four, even though the raw ETA hasn’t changed. We recommend preparing for the 18:18 alternative.”

**1:10** — “The next check confirms persistent risk, and a heads-up appears. We avoid repeatedly alerting the passenger for the same risk episode.”

**1:22** — “Then the inbound platform changes from two to eight, and the latest ETA moves two minutes later. The longer crossing adds six more minutes. Our previous backup loses eight minutes of margin, so RailMargin explicitly withdraws the 18:18 recommendation. The replacement leaves at 18:42 with an eighteen-minute margin. This is not another delay tracker: the decision itself changes and explains why.”

**1:51** — “Every viewed decision can be exported for inspection. The AWS backend uses API Gateway, Lambda and DynamoDB. Independently, EventBridge evaluates operator journeys, and SNS sends alerts. This genuine email and CloudWatch event share the same event ID.” *(If real evidence is not available in this recording, replace the final sentence with: “The architecture supports scheduled SNS alerts; this screen shows the browser replay and its audit trail.”)*

**2:12** — “Across fourteen synthetic scenarios, we warned in ten out of ten disrupted cases versus two for our point-ETA baseline. We picked workable backups in ten versus six. We also disclose one unnecessary final warning among four caught connections and three conservative backup choices. These are synthetic results, not real-world accuracy.”

**2:35** — “Passengers can also enter their own train timings and view current modeled fog context. Train schedules and seat availability are not live verified. RailMargin makes uncertainty actionable, so passengers know when to rethink their journey.”

## Final submission gate
- Fully signed-out public link and video under 3 minutes.
- All UI labels and alert evidence legible; test on phone.
- Explicit synthetic disclosure and evidence caveat remain visible.
- Include actual AWS services used, MIT license, Open-Meteo attribution, AI tooling disclosure and team credits.
- Never describe the estimate as a guarantee or call the benchmark true railway accuracy.
