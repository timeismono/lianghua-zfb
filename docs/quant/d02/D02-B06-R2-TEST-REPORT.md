# D02-B06-R2 Test Report

- New: `backend/tests/test_quant2_d02b06_r2_quality.py` (14 nodes),
  covering all 12 forced counterexamples end-to-end where DB/B05/
  rule registration is involved, plus corporate-action identity
  six scenarios, API rule/section-audit chain, and script node
  contract.
- B06 required nodes: 51 -> 65 (31 B06 + 20 R1 + 14 R2), all
  retained in the Docker acceptance script RequiredNodes.
- Backend: 617 -> 631 collected. B05 92专项 nodes untouched.
- Corrected semantically-wrong assertions (original samples kept
  as negatives, reasons recorded in-test): R1 conflicted-evidence
  positive, fund >20% fully-qualified, explainable-missing without
  evidence (2 places).
- Full suite: 623 passed + 8 failed, all 8 from /tmp exhaustion
  (embedded-PG dirs, "No space left" in log); log retained in the
  evidence pack. After cleanup those exact 8 nodes re-ran green
  (8 passed), so 631/631 across the retained logs/JUnit.
- Docker/PowerShell: NOT_RUN in this environment; owner Windows
  Docker PostgreSQL acceptance pending independent audit.
