# D02-B04-R3 Implementation Report

Baseline R2 candidate `3d6f0b23d18d2fca37c1ff25ae2ba2f59e95409c`.
Owner Run `20261218222059-221296`: 37 schema-contract entries
passed, 40 tests passed, 1 failed
(`test_b04_frozen_spec_unchanged`), cleanup passed. Owner
diagnosis: `core.autocrlf=true`, six frozen files i/lf w/crlf,
raw SHA256 0/6, LF-normalized 6/6, CRLF_ONLY_DIFFERENCE 6/6,
CONTENT_MISMATCH 0/6, `git status --short` clean.

Root cause: the acceptance script mounted the working-tree
`docs/quant/s02-4` directory into the test container, so the
raw-byte frozen test hashed CRLF working-tree bytes.

Fix (acceptance script + tests only; no business/ORM/migration/
PIT/gate change; frozen files, expected hashes and the original
frozen test unchanged):

1. `$script:FrozenSpec` contract: six files, repo paths, expected
   raw SHA256 from the A02 freeze record.
2. Six frozen files are candidate-manifest entries (whitelist +
   must-list); manifest hash must equal the frozen raw hash.
3. `New-FrozenContext` extracts each file from the locked commit
   into `frozen-ctx` under the controlled dir (outside work tree)
   via binary-safe `git cat-file blob <ExpectedGitSha>:<path>`
   with stdout `BaseStream.CopyTo` to file. No PS 5.1 text
   redirection/pipeline is used for blob export.
4. Three-way agreement per file: freeze-record raw SHA256 ==
   manifest hash == controlled-copy raw SHA256 (6/6); exactly six
   files in the controlled context.
5. Working-tree copy verified separately: its LF-normalized hash
   must equal the freeze hash, i.e. only the proven CRLF
   conversion may differ; any content difference blocks.
6. Only the verified controlled directory is mounted read-only
   (`:/accept-frozen:ro`); the working tree is never mounted.
   Manifest is also mounted read-only for the pytest run
   (`D02B04_MANIFEST=/accept-manifest.txt`).
7. Controlled frozen dir is in the cleanup list with removal +
   absence verification; cleanup failure blocks PASS.
8. Frozen extraction/verification runs in preflight too, before
   any Docker resource is created.
9. Seven R3 regression tests added to the fixed node list
   (41 -> 48); R1/R2 node-count assertions updated 41 -> 48
   (count only, no weakening).

Docker/PowerShell in the development environment: NOT_RUN
(no Docker, no PowerShell). Owner re-acceptance required.
