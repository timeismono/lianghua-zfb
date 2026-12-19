# D02-B06-R2 Cross-Source Consistency Report

- B05-invalid evidence (binding failure, tampered secondary bound
  record, flipped `result_status` string, `verification_cutoff`
  not strictly before observed/query cutoff) contributes zero to
  every B06 VERIFIED coverage notion — end-to-end DB tests.
- B05 really generated `VERIFIED_HISTORICAL_PIT` evidence counts
  only as historical; `VERIFIED_CURRENT` only as current; neither
  grants formal-research eligibility (always 0 / BLOCKED).
- Validation covers all bound records, actual versions, raw
  hashes, trust levels, PIT times, source lineage, B04 proof,
  complete manifest and evidence hash, plus supersedes and
  governance timing at the cutoff — via the sealed B05 code path,
  not a B06 reimplementation.
