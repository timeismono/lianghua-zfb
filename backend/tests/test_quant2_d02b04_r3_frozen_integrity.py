"""D02-B04-R3 cross-platform frozen-spec integrity.

Owner failure Run 20261218222059-221296: 37 schema-contract entries
passed, 40 tests passed, only test_b04_frozen_spec_unchanged
failed, cleanup passed. Owner diagnosis: core.autocrlf=true, all
six frozen files i/lf w/crlf, raw SHA256 0/6, LF-normalized 6/6,
CRLF_ONLY_DIFFERENCE 6/6, CONTENT_MISMATCH 0/6, git status clean.
Root cause: the acceptance script mounted the working-tree
docs/quant/s02-4 directory into the test container, so the raw-byte
frozen test hashed CRLF working-tree bytes.

Fix (script): the six frozen files are in the candidate manifest;
each is extracted as verbatim binary bytes from the LOCKED commit
(git cat-file blob, stdout BaseStream.CopyTo file -- no PS 5.1 text
redirection) into a controlled directory outside the work tree;
raw SHA256 must match the freeze record 6/6 and the manifest; the
working-tree copy may differ only by CRLF conversion; only the
verified controlled directory is mounted read-only; it is removed
in cleanup with absence verified. Frozen files, expected hashes
and the original frozen test are unchanged.

These tests parse the actual $script:FrozenSpec contract and the
actual extraction/verification mechanism out of the acceptance
script and execute that mechanism (same git cat-file blob command,
binary capture) where a Git work tree is available; inside the
owner test container they verify the controlled copies the script
extracted plus the mounted manifest. No functionally-similar
substitute contract is maintained here: names, paths and expected
hashes all come from the script.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

from tests.test_quant2_d02b04_r1_schema_contract import _script_text

REPO = Path(__file__).resolve().parents[2]


def _spec() -> list[tuple[str, str, str]]:
    s = _script_text()
    block = re.search(r"\$script:FrozenSpec = @\((.*?)\)", s, re.S)
    assert block, "FrozenSpec table not found in acceptance script"
    entries = re.findall(r'"([^"|]+)\|([^"|]+)\|([0-9a-f]{64})"',
                         block.group(1))
    assert len(entries) == 6, entries
    return entries


def _lf_sha256(data: bytes) -> str:
    return hashlib.sha256(
        data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")).hexdigest()


def _workspace_accepted(data: bytes, want: str) -> bool:
    # Script rule: working tree may differ only by CRLF conversion.
    return _lf_sha256(data) == want


def _controlled_accepted(path: Path, want: str) -> bool:
    # Script rule: controlled copy raw bytes must match exactly.
    return path.is_file() and \
        hashlib.sha256(path.read_bytes()).hexdigest() == want


def _blob_bytes(rel: str) -> bytes:
    # The exact command the script runs (binary stdout capture).
    out = subprocess.run(
        ["git", "-C", str(REPO), "cat-file", "blob", "HEAD:" + rel],
        capture_output=True)
    assert out.returncode == 0, (rel, out.stderr)
    return out.stdout


def _frozen_source_bytes(name: str, rel: str) -> bytes:
    env_dir = os.environ.get("D02B04_FROZEN_DIR")
    if env_dir and (Path(env_dir) / name).is_file():
        return (Path(env_dir) / name).read_bytes()
    return _blob_bytes(rel)


def test_b04r3_frozen_spec_contract_and_mechanism():
    s = _script_text()
    spec = _spec()
    assert len({e[0] for e in spec}) == 6
    for name, rel, want in spec:
        assert rel == "docs/quant/s02-4/" + name
        # frozen files are candidate-manifest must-entries
        assert s.count(rel) >= 2, rel
    # binary-safe extraction mechanism, no text redirection of blobs
    assert "cat-file blob" in s
    assert "RedirectStandardOutput = $true" in s
    assert "StandardOutput.BaseStream.CopyTo" in s
    assert not re.search(r"cat-file[^\n]*>", s)
    assert "New-FrozenContext" in s
    # only the verified controlled dir is mounted, read-only;
    # the working-tree frozen directory is never mounted
    assert '$frozenMount = $script:FrozenCtx + ":/accept-frozen:ro"' in s
    assert 'Join-Path $ProjectDir "docs/quant/s02-4") + ":/accept-frozen' \
        not in s
    # three-way agreement + CRLF-only working-tree rule in script
    assert "manifest hash equals frozen raw SHA256" in s
    assert "working-tree frozen file differs only by CRLF" in s
    assert "controlled frozen copy raw SHA256 matches freeze record" in s
    # controlled dir is cleaned with absence verification
    assert "$script:FrozenCtx)) {" in s
    nodes = re.findall(r'"(tests/test_[^"]+::test_[^"]+)"', s)
    assert len(nodes) == 48 and len(set(nodes)) == 48
    assert "exactly 48 required D02-B04+R1+R2+R3 nodes" in s


def test_b04r3_git_blob_extraction_raw_hashes(tmp_path):
    spec = _spec()
    if (REPO / ".git").exists() and shutil.which("git"):
        # Dev/host: execute the script's extraction mechanism from
        # the locked commit (HEAD here) into a controlled dir.
        ctx = tmp_path / "frozen-ctx"
        ctx.mkdir()
        for name, rel, want in spec:
            dst = ctx / name
            dst.write_bytes(_blob_bytes(rel))
            assert _controlled_accepted(dst, want), name
        assert sorted(p.name for p in ctx.iterdir()) == \
            sorted(e[0] for e in spec)
    else:
        # Owner container: the script already extracted the blobs;
        # verify its controlled copies raw 6/6, exactly six files.
        env_dir = os.environ.get("D02B04_FROZEN_DIR")
        assert env_dir, "no Git tree and no D02B04_FROZEN_DIR"
        ctx = Path(env_dir)
        for name, rel, want in spec:
            assert _controlled_accepted(ctx / name, want), name
        assert sorted(p.name for p in ctx.iterdir()) == \
            sorted(e[0] for e in spec)


def test_b04r3_lf_and_crlf_workspace_accepted():
    for name, rel, want in _spec():
        blob = _frozen_source_bytes(name, rel)
        assert hashlib.sha256(blob).hexdigest() == want, name
        # LF working tree: raw and LF-normalized both match.
        assert _workspace_accepted(blob, want), name
        # CRLF working tree (owner autocrlf case): raw differs,
        # LF-normalized matches -> accepted, content untouched.
        crlf = blob.replace(b"\n", b"\r\n")
        assert hashlib.sha256(crlf).hexdigest() != want, name
        assert _workspace_accepted(crlf, want), name


def test_b04r3_content_tamper_blocked():
    for name, rel, want in _spec():
        blob = _frozen_source_bytes(name, rel)
        tampered = blob + b"\ntampered\n"
        assert not _workspace_accepted(tampered, want), name
        crlf_tampered = tampered.replace(b"\n", b"\r\n")
        assert not _workspace_accepted(crlf_tampered, want), name
        flipped = bytearray(blob)
        flipped[len(flipped) // 2] ^= 0x01
        assert not _workspace_accepted(bytes(flipped), want), name


def test_b04r3_blob_hash_mismatch_and_missing_blocked(tmp_path):
    spec = _spec()
    name, rel, want = spec[0]
    blob = _frozen_source_bytes(name, rel)
    wrong = "0" * 64
    # blob/hash mismatch: neither workspace nor controlled passes
    assert not _workspace_accepted(blob, wrong)
    dst = tmp_path / name
    dst.write_bytes(blob)
    assert not _controlled_accepted(dst, wrong)
    # missing controlled copy blocks
    assert not _controlled_accepted(tmp_path / "missing.md", want)
    if (REPO / ".git").exists() and shutil.which("git"):
        # extracting a missing blob fails closed (nonzero exit),
        # which the script turns into an assertion failure
        out = subprocess.run(
            ["git", "-C", str(REPO), "cat-file", "blob",
             "HEAD:docs/quant/s02-4/DOES-NOT-EXIST.md"],
            capture_output=True)
        assert out.returncode != 0
    s = _script_text()
    assert "git cat-file blob " in s and "exit=" in s


def test_b04r3_manifest_controlled_copy_consistency(tmp_path):
    spec = _spec()
    manifest_env = os.environ.get("D02B04_MANIFEST")
    if manifest_env:
        lines = Path(manifest_env).read_text(
            encoding="ascii").splitlines()
        manifest = {}
        for line in lines:
            if "  " in line:
                digest, rel = line.split("  ", 1)
                manifest[rel] = digest
        env_dir = Path(os.environ["D02B04_FROZEN_DIR"])
        for name, rel, want in spec:
            assert manifest.get(rel) == want, rel
            assert _controlled_accepted(env_dir / name, manifest[rel])
    else:
        # Host: manifest lines are LF hashes of tracked files; for
        # frozen files that must equal the raw freeze hash, and a
        # tampered manifest line must be detected against the copy.
        for name, rel, want in spec:
            blob = _frozen_source_bytes(name, rel)
            assert _lf_sha256(blob) == want, name
            dst = tmp_path / name
            dst.write_bytes(blob)
            assert _controlled_accepted(dst, want)
            assert not _controlled_accepted(dst, "f" * 64)
    s = _script_text()
    assert "manifest contains frozen file" in s
    assert "D02B04_MANIFEST=/accept-manifest.txt" in s


def test_b04r3_cleanup_failure_blocks_pass(tmp_path):
    s = _script_text()
    # Script cleanup removes FrozenCtx and verifies absence; any
    # remainder is a cleanup error and PASS requires CleanupOk.
    assert re.search(
        r"foreach \(\$d in @\(\$script:BuildCtx.*\$script:FrozenCtx\)\)",
        s)
    assert 'if (Test-Path $d) {' in s
    assert "build context still exists" in s
    assert "$script:MainOk -and $script:CleanupOk" in s
    # Behavioural mirror of that rule on a real directory:
    ctx = tmp_path / "frozen-ctx"
    ctx.mkdir()
    (ctx / "A02-PIT-DATA-SPEC.md").write_bytes(b"x")

    def cleanup_ok(path: Path, remover) -> bool:
        remover(path)
        return not path.exists()

    # remover that leaves the directory -> cleanup fails -> no PASS
    assert not cleanup_ok(ctx, lambda p: None)
    assert ctx.exists()
    # real removal -> absence verified
    assert cleanup_ok(ctx, shutil.rmtree)
    assert not ctx.exists()
