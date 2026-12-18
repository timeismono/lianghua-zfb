# D02-B04-R3 Frozen Integrity Report

Locked R2 candidate `3d6f0b23d18d2fca37c1ff25ae2ba2f59e95409c`
Git blob raw SHA256, verified in the development environment via
binary `git cat-file blob <sha>:docs/quant/s02-4/<file>`:

| File | Blob raw SHA256 | Freeze record |
|---|---|---|
| A02-PIT-DATA-SPEC.md | 79a76a1cda571c252e7f7e4772f7d214c7b3469b150c88f0cf473a732f97a671 | match |
| A02-DATA-DICTIONARY.md | a8de94a41814b451e92a7cfa32cf5f5bdd3975b3879a95c68b54aae88f4268b9 | match |
| A02-DATA-FOUNDATION-DESIGN.md | 8e6ffd7434692b734c594ff2d5ea5e46f05e7756f3c9e1dd7baa23c74f3e4edd | match |
| A02-ACCEPTANCE-CRITERIA.md | 39004e4f3361cfcd5fdae789d129968451cf4652b3196e2247cca9d0377ae80c | match |
| A02-DATA-SOURCE-MATRIX.md | f02f5213d801e6cbfa36e9634679e3273d1a12ae0fc31bd0064153a2b5be3627 | match |
| A02-FINAL-REVIEW-R1.2.md | 18fc1ee81c89cb24c123977aa9ed4ce29d2616042c54ed72474364d1b43cd6a3 | match |

6/6 match. Frozen files, expected hashes and
`test_b04_frozen_spec_unchanged` were not modified.

Owner working-tree evidence (terminal result, original logs not
read here): autocrlf=true, i/lf w/crlf, raw 0/6, LF 6/6,
CRLF_ONLY 6/6, CONTENT_MISMATCH 0/6. The script now accepts a
working-tree copy only when its LF-normalized hash equals the
freeze hash, and mounts only verbatim locked-commit blob bytes
whose raw hash equals the freeze hash and the manifest hash.
No hash was changed, no test skipped, no assertion relaxed, and
no content difference is ignored: tamper, blob/hash mismatch,
missing file and manifest inconsistency all block (R3 tests).
