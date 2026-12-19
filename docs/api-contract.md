# WinterSafe AI · Fog Mode — Frozen v1 API & Data Contract

> **Status:** Frozen for Dec 17 team handoff (Arnav -> Saarang, Neev, Naitik)  
> **Timezone:** All timestamps MUST be timezone-aware ISO-8601 strings in IST (`+05:30`), e.g. `2026-12-20T17:35:00+05:30`.  
> **Synthetic Disclosure:** All v1 reference fixtures (`DEMO_JCT`, `WS-101`, `WS-212`, `WS-218`, `WS-242`) are synthetic and MUST be surfaced with `"is_synthetic": true` in API responses and labeled in UI/video/README.

**Implementation Status:** The Lambda API and DynamoDB/SNS/EventBridge infrastructure are deployed in stack `wintersafe-ai-fog-mode` in `ap-south-1`. API base URL: <https://vs04la5ze9.execute-api.ap-south-1.amazonaws.com>. Replay and manual API smoke tests passed. The SNS team inbox is confirmed; end-to-end scheduled alert and CloudWatch event correlation still need a seeded `operator_replay` trip.

---

## 1. Canonical Identifiers

| Entity | Format / Convention | Demo Values |
| --- | --- | --- |
| `corridor_id` | slug | `demo-fog-corridor-v1` |
| `station_id` | uppercase alphanumeric + `_` | `ORIG_NORTH`, `DEMO_JCT`, `DEST_SOUTH` |
| `run_id` | `<YYYY-MM-DD>:<SERVICE_CODE>` | `2026-12-20:WS-101`, `2026-12-20:WS-212`, `2026-12-20:WS-218`, `2026-12-20:WS-242` |
| `trip_id` | `trip_<ulid_or_uuid_short>` | `trip_demo_20261220_01` |
| `bearer_token` | unguessable 32-byte URL-safe token per trip | Returned once on `POST /trips`; sent via `Authorization: Bearer <token>` |
| `episode_id` | `ep_<n>` | `ep_1` |
| `alert_id` | `alrt_<trip_id>_<seq>` | `alrt_trip_demo_01_001` |
| `event_id` | AWS EventBridge / Lambda request correlation ID | `eb_20261220T174900_0001` |

---

## 2. Enums

- `transfer_preference`: `"standard"` | `"extra_time"` (`extra_time` adds `+5` minutes to both lower and upper bounds of the transfer band).
- `mode`: `"replay"` | `"manual"` | `"operator_replay"` (only operator-seeded trips may trigger SNS email in AWS; public `"replay"` stays in-app).
- `train_state`: `"estimated"` | `"arrived"` | `"departed"` | `"cancelled"` | `"unavailable"`
- `source`: `"synthetic_replay"` | `"manual_rider"` | `"scheduled_timetable"` | `"operator_seed"`
- `status`: `"on_track"` | `"at_risk"` | `"likely_miss"` | `"status_unavailable"`
- `freshness.state`: `"fresh"` (age `<= 10m`) | `"stale"` (`10m < age <= 25m`, `+8m` late-bound widening) | `"expired"` (`age > 25m`) | `"unavailable"` (no observation)
- `departure_basis`: `"scheduled_assumption"` | `"observed_estimate"` | `"actual_departed"` | `"cancelled"`
- `transfer_band.category`: `"same_platform"` (`6-9m`) | `"nearby_known"` (`12-16m`) | `"long_crossing"` (`18-22m`) | `"unknown_platform"` (`16-24m`)
- `alert_episode.state`: `"none"` | `"watching"` | `"alerted"` | `"resolved"`
- `latest_alert.trigger_type`: `"risk_headsup"` | `"risk_headsup_overdue"` | `"escalation_likely_miss"` | `"backup_changed"` | `"escalation_and_backup_changed"` | `"backup_withdrawn"` | `"cancelled"` | `"status_unavailable"`
- `latest_alert.delivery_state`: `"in_app_only"` | `"claimed"` | `"published"` | `"confirmed"` | `"failed"` | `"uncertain"`

---

## 3. Core Schemas

### 3.1 Trip Input (`POST /trips`)

```json
{
  "corridor_id": "demo-fog-corridor-v1",
  "inbound_run_id": "2026-12-20:WS-101",
  "onward_run_id": "2026-12-20:WS-212",
  "interchange_station_id": "DEMO_JCT",
  "destination_station_id": "DEST_SOUTH",
  "transfer_preference": "standard",
  "mode": "replay"
}
```

**Response (`201 Created`):**
Returns `trip_id`, `trip_token` (bearer secret, returned on creation only), `trip` metadata, and initial `decision` (`GET /trips/{id}` shape).

### 3.2 Observation (`POST /trips/{id}/updates`)

```json
{
  "run_id": "2026-12-20:WS-101",
  "stop_id": "DEMO_JCT",
  "observed_at": "2026-12-20T17:49:00+05:30",
  "source": "manual_rider",
  "timing_bounds": {
    "earliest": "2026-12-20T17:56:00+05:30",
    "latest": "2026-12-20T18:02:00+05:30"
  },
  "platform": "8",
  "train_state": "estimated"
}
```

**Validation Rules:**
1. `observed_at`, `timing_bounds.earliest`, `timing_bounds.latest` MUST include explicit timezone offsets (`+05:30` / aware).
2. `timing_bounds.earliest <= timing_bounds.latest` (and equal when `train_state` is `"arrived"` or `"departed"`). `timing_bounds` may be `null` only when `train_state` is `"cancelled"` or `"unavailable"`.
3. **Monotonicity / Idempotency:** For a given `(trip_id, run_id, stop_id)`, if `observed_at <= latest_snapshot.observed_at`, reject with `409 Conflict` (`"error": "stale_or_duplicate_observation"`).
4. In DynamoDB, enforce with `observed_at_epoch_ms < :new_epoch_ms` and conditional key protection. The implementation rejects older or duplicate observations with HTTP `409`.

### 3.3 Replay Advance (`POST /trips/{id}/replay/advance`)

Optional body `{ "target_step": 2 }` or empty `{}` to advance to the next checkpoint in `fixtures/v1/demo_replay.json`.
Only valid when `trip.mode` is `"replay"` or `"operator_replay"`.

### 3.4 Decision Payload (`GET /trips/{id}` and response of `POST /updates` & `POST /replay/advance`)

```json
{
  "trip_id": "trip_demo_20261220_01",
  "is_synthetic": true,
  "mode": "replay",
  "corridor_id": "demo-fog-corridor-v1",
  "interchange_station": { "station_id": "DEMO_JCT", "name": "Demo Junction" },
  "destination_station": { "station_id": "DEST_SOUTH", "name": "South Terminal" },
  "transfer_preference": "standard",
  "replay_state": {
    "step_index": 3,
    "total_steps": 4,
    "step_id": "frame_3_eta_and_platform_shift",
    "synthetic_clock": "2026-12-20T17:49:00+05:30"
  },
  "decision": {
    "evaluated_at": "2026-12-20T17:49:00+05:30",
    "status": "likely_miss",
    "status_label": "Likely miss",
    "next_action": "Review the replacement.",
    "headline": "Likely miss for 18:12 — switch to 18:42 (arrive by 18:20).",
    "reason": "Even the earliest ready time (18:14) is 2 min after 18:12. Backup changed from 18:18 to 18:42. The latest ETA moved 2 min later and the platform change added 6 min to the longest estimated transfer.",
    "freshness": {
      "state": "fresh",
      "age_minutes": 0,
      "observed_at": "2026-12-20T17:49:00+05:30",
      "widening_applied_minutes": 0,
      "source": "synthetic_replay"
    },
    "inbound": {
      "run_id": "2026-12-20:WS-101",
      "service_code": "WS-101",
      "train_state": "estimated",
      "platform": "8",
      "eta_raw": {
        "earliest": "2026-12-20T17:56:00+05:30",
        "latest": "2026-12-20T18:02:00+05:30"
      },
      "eta_effective": {
        "earliest": "2026-12-20T17:56:00+05:30",
        "latest": "2026-12-20T18:02:00+05:30"
      }
    },
    "transfer_band": {
      "category": "long_crossing",
      "inbound_platform": "8",
      "onward_platform": "3",
      "min_minutes": 18,
      "max_minutes": 22,
      "extra_time_applied": false
    },
    "ready_window": {
      "earliest": "2026-12-20T18:14:00+05:30",
      "latest": "2026-12-20T18:24:00+05:30"
    },
    "original_service": {
      "run_id": "2026-12-20:WS-212",
      "service_code": "WS-212",
      "departure_scheduled": "2026-12-20T18:12:00+05:30",
      "departure_window": {
        "earliest": "2026-12-20T18:12:00+05:30",
        "latest": "2026-12-20T18:12:00+05:30"
      },
      "departure_basis": "scheduled_assumption",
      "platform": "3",
      "train_state": "estimated",
      "arrival_cutoff": "2026-12-20T17:50:00+05:30",
      "margin_minutes": -12,
      "earliest_shortfall_minutes": 2
    },
    "recommended_candidate": {
      "run_id": "2026-12-20:WS-242",
      "service_code": "WS-242",
      "departure_scheduled": "2026-12-20T18:42:00+05:30",
      "departure_window": {
        "earliest": "2026-12-20T18:42:00+05:30",
        "latest": "2026-12-20T18:42:00+05:30"
      },
      "departure_basis": "scheduled_assumption",
      "arrival_at_destination_scheduled": "2026-12-20T19:55:00+05:30",
      "platform": "3",
      "transfer_band": {
        "category": "long_crossing",
        "inbound_platform": "8",
        "onward_platform": "3",
        "min_minutes": 18,
        "max_minutes": 22,
        "extra_time_applied": false
      },
      "arrival_cutoff": "2026-12-20T18:20:00+05:30",
      "margin_minutes": 18,
      "is_next_day": false,
      "is_provisional": false,
      "ticket_seat_status": "unverified",
      "selection_reason": "Earliest remaining departure clearing ready window (18:14–18:24) with 18 min conservative margin and 18:20 arrival cut-off."
    },
    "withdrawn_candidate": {
      "run_id": "2026-12-20:WS-218",
      "service_code": "WS-218",
      "departure_scheduled": "2026-12-20T18:18:00+05:30",
      "previous_margin_minutes": 2,
      "new_margin_minutes": -6,
      "reason": "Backup changed from 18:18 to 18:42. The latest ETA moved 2 min later and the platform change added 6 min to the longest estimated transfer."
    },
    "no_backup_message": null,
    "extra_time_preview": null,
    "alert_episode": {
      "episode_id": "ep_1",
      "state": "alerted",
      "consecutive_risk_checks": 0,
      "consecutive_ontrack_checks": 0,
      "last_recommended_run_id": "2026-12-20:WS-242"
    },
    "latest_alert": {
      "alert_id": "alrt_trip_demo_01_002",
      "event_id": "eb_20261220T174900_0001",
      "episode_id": "ep_1",
      "trigger_type": "escalation_and_backup_changed",
      "title": "Likely miss for 18:12 — switch to 18:42",
      "message": "Even the earliest ready time (18:14) is 2 min after 18:12. Backup changed from 18:18 to 18:42. The latest ETA moved 2 min later and the platform change added 6 min to the longest estimated transfer.",
      "created_at": "2026-12-20T17:49:00+05:30",
      "delivery_state": "in_app_only"
    }
  }
}
```

---

## 4. Engine Edge-Case Rules (Frozen)

1. **Freshness & Widening:**
   - Computed on each evaluation from `age = evaluated_at - observed_at` (never accumulated across checks).
   - `0 <= age <= 10 min` -> `fresh` (`+0 min`).
   - `10 < age <= 25 min` -> `stale` (`+8 min` added once to `eta_raw.latest`).
   - `age > 25 min` -> `expired` -> `status_unavailable` (unless inbound `train_state == "arrived"`).
   - If inbound `train_state == "arrived"`, pin `eta_raw.earliest = eta_raw.latest = actual_arrival_time`, `widening = 0`.
2. **Stale Onward Observations:**
   - If an onward departure observation is missing or expired (`> 25 min`), fall back to its scheduled departure with `departure_basis = "scheduled_assumption"`.
   - Never let an old reported delay make a train whose scheduled time has passed look catchable past `evaluated_at` without a fresh (`<= 25 min`) onward estimate confirming the delayed departure is still strictly after `evaluated_at`.
   - Exclude any candidate where `departure_window.earliest <= evaluated_at` or `train_state == "departed"` or `train_state == "cancelled"`.
3. **Status Priority:**
   - Confirmed cancellation of original onward service -> `likely_miss` (explicit cancellation headline, immediate recovery, alert on next check).
   - Original onward service already departed (`departure_window.earliest <= evaluated_at` or `departed`) and rider not boarded -> `likely_miss` (or if inbound unavailable/expired -> `status_unavailable` with provisional options).
   - Expired or missing inbound observation -> `status_unavailable` (provisional scheduled options, margins `null`).
   - `ready_window.latest <= D_l` -> `on_track`.
   - `ready_window.earliest > D_u` AND (`fresh` OR `inbound.train_state == "arrived"`) -> `likely_miss`.
   - Otherwise (overlapping windows OR `ready_window.earliest > D_u` while `stale`) -> `at_risk`.
4. **Alert Episode Rules:**
   - Two consecutive 1-minute `at_risk` checks inside `[arrival_cutoff - 30 min, arrival_cutoff]` trigger one `risk_headsup` (or `risk_headsup_overdue` when `freshness.state == "stale"`).
   - `likely_miss` or confirmed `cancelled` triggers an alert on the next check.
   - While alerted and rider decision is still pending (before original/recommended departure passes): backup change, backup withdrawal, or transition to `status_unavailable` emits one update alert. Same-check escalation + backup change combines into `"escalation_and_backup_changed"`.
   - Two consecutive `fresh` `on_track` checks reset the episode (`state = "resolved"`).
   - Stop pushing alerts once the applicable onward departure has passed.
   - DynamoDB alert idempotency key: `ALERT#<trip_id>#<episode_id>#<trigger_type>#<transition_seq>` written with `attribute_not_exists(pk)` BEFORE calling SNS `publish`.
