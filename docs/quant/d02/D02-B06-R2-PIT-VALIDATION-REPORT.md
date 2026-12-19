# D02-B06-R2 PIT Validation Report

- Strict `available_at < cutoff` for qualified in census, pit and
  section modes; equality is leakage in a claimed section.
- Census future-only and NULL-only domains: stored logical = 1,
  PIT-visible = 0, qualified = 0, no batch failure (mere storage
  is not leakage).
- Section claim of a future row: qualified = 0, batch FAIL.
  Real-ID audit: claiming a superseded version or an unknown ID
  fails the batch; claiming the legitimately selected version
  qualifies.
- Recent INVALID data does not mask historical staleness
  (latest observed 2026-12-18 vs latest qualified 2026-11-01 in
  the DB regression).
- Corporate-action identity: different securities sharing one
  `logical_event_id` stay distinct; distinct explicit IDs stay
  distinct; plain version joins a single explicit identity
  (ex-date revision A->B->A); weak-key ambiguity and
  bridge-between-explicit-IDs add no valid coverage; same-instant
  conflict qualifies none.
