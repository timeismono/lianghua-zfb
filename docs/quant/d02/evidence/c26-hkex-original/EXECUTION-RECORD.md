# C26 HKEX original-evidence supplement (2026-12-27)

Owner approval 2026-12-27 15:34 HKT, executed serially after C25
deployment + batch-readiness confirmation. Supplement only, not
re-admission: no re-ingest, formal unchanged, 0033 deferred.

## Evidence pack

`HKEX-2026-CT075-25-ORIGINAL-EVIDENCE-20261227.zip` SHA256
`0dd62347a83a656c24b447769f39589edd2b3c1d325b3c478bdb14bccc986fc8`;
`hkex-ct-075-25-zh.pdf` 395,566 bytes SHA256
`e9868c877a691df9829a79ee41771a5ec6ded6dc3732e3c13b5bb07b86849a41`
(zh-HK CT/075/25, claimed publication 2025-06-02, official
cc_SEHK_CT_075_2025.pdf; Chinese hash never bound to English ce_
URL); capture-metadata `b8b7fc96...`, REVIEW `c539eac7...`,
SHA256SUMS 3/3 OK. Hashes re-verified on PC after transfer.
PDF bytes stay in the owner pack / PC
`C:\Users\Public\pfm-c26-hkex-20261227`; metadata + review copied
here, original bytes not committed to the public repo.

## Registration path

Existing announcement `CT/075/25` (pk
`7bba61b6-b602-4eb1-a1e8-570f5e575895`, STRUCTURED_TRANSCRIPTION,
source_document_sha256 NULL, VERIFIED 2026-12-26) is unique on
(market, announcement_id) and history is never overwritten, so
the original was registered as a new ORIGINAL_DOCUMENT record
`CT/075/25-ZH-ORIGINAL-SUPPLEMENT` whose structured payload links
the original pk, carries corrected 2026-04-06/04-07 labels
(transcription had them swapped; dates/status unchanged) and the
label-swap audit note. Server computed source_document_sha256
from real PDF bytes. Submitter `claude-dev-agent`, reviewer
owner `3266492408`, separation enforced by service layer.
One-off containers only: QUANT2 + CALENDAR_EVIDENCE_INTAKE on,
reviewer allowlist owner-only in review mode; running api stayed
23 switches false / 4 allowlists empty throughout.

## Execution

- dry-run: DRY_RUN_WOULD_REGISTER, zero delta; day-by-day match
  vs ingested HKEX rows (365, closed 118, half 3, open 247).
- register: REGISTERED_PENDING pk
  `18e8af6e-8269-490a-af12-e2660b097bb3`, observed_at
  2026-12-27T08:43:51Z (server time, not backfilled),
  announcements 4->5, all else unchanged.
- review: VERIFIED_SUPPLEMENT, method
  MANUAL_ORIGINAL_DOCUMENT_REVIEW, verified_by owner,
  verified_at 2026-12-27T08:44:09Z, reviews 4->5.
- Idempotent rerun register+review: ALREADY_DECIDED x2, zero
  delta. Final counts: announcements 5, reviews 5, snapshots 4,
  calendar 1460, HKEX 365, nav 773175/262, funds 30915,
  Alembic 0032. Health 200, quant2 404, switches all off.
- structured_payload_sha256
  `2c093e02160131be9512d143044b2b46c34a1f6eca67a6de4e907932b43079f8`.
- formal_use_allowed=false, AUTHORITATIVE_CALENDAR UNKNOWN,
  research/live BLOCKED, historical transcription/review/
  available_at preserved. Execute script:
  hkex_original_supplement_execute.py (SHA256 a520d94e... on PC).
