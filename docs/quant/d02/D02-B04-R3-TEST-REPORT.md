# D02-B04-R3 Test Report

New file `backend/tests/test_quant2_d02b04_r3_frozen_integrity.py`
(7 tests, all in the fixed required-node list; total 48). Tests
parse the actual `$script:FrozenSpec` contract and extraction
mechanism from the acceptance script and execute the same
`git cat-file blob` binary extraction where a Git tree exists;
in the owner container they verify the script-extracted
controlled copies and mounted manifest.

Coverage: contract/mechanism (binary export, no text redirection,
controlled-only read-only mount, cleanup membership); Git blob
extraction raw 6/6; LF and CRLF working tree accepted; content
tamper (append, CRLF+tamper, byte flip) blocked; blob/hash
mismatch and missing file/blob blocked; manifest vs controlled
copy consistency (incl. tampered manifest detection); cleanup
failure blocks PASS.

Results (development environment, embedded PostgreSQL where
applicable -- NOT Docker):

- R3 tests: 7 passed. Container-environment simulation
  (D02B04_FROZEN_DIR + D02B04_MANIFEST + script env, incl.
  original frozen test): 8 passed.
- Fixed required nodes: 48 passed (first attempt 45 passed /
  3 failed because /tmp filled during embedded-PG initdb;
  failure log retained in the evidence pack, /tmp cleaned,
  full 48 re-run passed).
- Backend full suite: 474 passed (467 + 7), 1 warning
  (starlette/anyio BlockingPortal deprecation, no business
  impact).
- Frozen six files: blob raw SHA256 6/6 vs freeze record.
- Alembic head unchanged `0023_quant2_d02b04_corp_action`;
  no migration change in R3.
- Docker PostgreSQL / PowerShell 5.1: NOT_RUN here.
