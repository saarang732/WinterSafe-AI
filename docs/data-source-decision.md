# Data-Source Evaluation & Decision Record

**Owner:** Arnav Gupta  
**Date:** Dec 17, 2026 (IST)  
**Decision:** Ship with **versioned synthetic JSON fixtures**, a **deterministic 4-checkpoint replay**, and **validated manual rider updates** (`POST /trips/{id}/updates`). Do **not** depend on a live rail feed for the MVP.

---

## 1. Evaluation Criteria

Per Section 5 of the Fog Mode Product Plan, any live feed candidate must satisfy all four criteria within a strict 60-minute check after creating the shared fixture:

1. **Permission:** Explicit authorization for automated polling / third-party hackathon usage.
2. **Dual-leg coverage:** Real-time estimates for both the inbound train and candidate onward departures at the same interchange, including platform assignments.
3. **Actual observation timestamps:** Source-side `observed_at` timestamps (essential for WinterSafe's 10-minute / 25-minute freshness and staleness widening rules).
4. **Sufficient quota & reliability:** Predictable availability during the Dec 18–20 build, EventBridge 1-minute polling, and video recording.

---

## 2. Candidate Assessment

| Source | Permission | Dual-leg + Platform | Observation Timestamps | Quota / Sprint Fit | Outcome |
| --- | --- | --- | --- | --- | --- |
| **Indian Railways NTES Passenger Portal** (`enquiry.indianrail.gov.in/ntes/`) | Human lookup only (no public developer API license) | Yes (lookup UI) | Partial / display-oriented | Scraping violates intent & brittle | **Rejected for automated feed**; useful only for human reference |
| **CRIS API-based NTES-IPIS Integration** (`API_based_NTES-IPIS_Integration.pdf`) | Restricted to authorized entities / station IPIS integrators | Yes | Yes | Cannot be provisioned inside hackathon window | **Rejected** (authorization restriction) |
| **Unofficial third-party aggregators / scrapers** | Unclear / often restricted | Inconsistent | Often missing true `observed_at` | Unreliable & license risk | **Rejected** |
| **Versioned Synthetic Fixture + Manual Updates** (`fixtures/v1/*.json`) | 100% owned (MIT) | Full (`WS-101` + `WS-212`/`218`/`242`) | Exact IST ISO-8601 `observed_at` | Deterministic, zero quota risk | **Selected for MVP** |

---

## 3. Disclosure & Architecture Impact

- Because the live feed check is not required to demonstrate the core decision engine (arrival cut-offs, staleness widening, and explicit backup withdrawal), locking the synthetic fixture tonight eliminates integration risk for Dec 18–20.
- All responses expose `"is_synthetic": true`, and the UI, README, and demo video explicitly disclose that `DEMO_JCT`, `WS-101`, `WS-212`, `WS-218`, and `WS-242` are synthetic.
- Because `POST /trips/{id}/updates` accepts the exact normalized observation contract (`run_id`, `stop_id`, `observed_at`, `source`, `timing_bounds`, `platform`, `train_state`), any authorized future rail feed adapter can plug directly into the same Python decision module without changing the engine or frontend.

## 4. Implementation Status

- The replay and manual update API accepts and validates the normalized contract.
- The synthetic replay uses the versioned fixtures in `fixtures/v1/`.
- Manual observations are evaluated with the repository reference evaluator so freshness, transfer bands, and backup selection remain consistent with the frozen rules.
- A future authorized data adapter can normalize source events into `POST /trips/{id}/updates`; no live feed is required for the Dec 20 MVP.
