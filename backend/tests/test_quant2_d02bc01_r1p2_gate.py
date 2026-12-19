"""D02-B-C01-R1-P2 final gate-boundary regressions.

Task 1: frontend async gate safety (request-start / fund / model
switch immediately blocks + clears, version token + AbortController
against stale responses, only ALLOWED+eligible=true consumes).
Task 2: PostgreSQL failure-path safety in test_c01_pg_gate_real
(no DDL before identity verification, cleanup only for this run's
successfully created+committed schema after re-verification,
connections always released, external PG needs complete per-run
isolated-instance credentials). PG paths are counted simulations
against the exact helper the real test uses.
"""
from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest

from tests.test_quant2_d02bc01_r1_gate import _accept_path
from tests.test_quant2_d02bc01_research_gate import (
    _assert_isolated_pg_url, _external_pg_credentials,
    _isolated_pg_schema,
    test_c01_pg_gate_real as _pg_gate_real)

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_REL = "docs/quant/d02/D02-B-C01-Docker-PG-Acceptance.ps1"
PG_URL = ("postgresql+psycopg://accept_admin:p@"
          "d02bc01-pg-20261219200100-123456:5432/"
          "d02bc01_accept_123456_tests")
PG_DB = "d02bc01_accept_123456_tests"
GOOD_ROW = (PG_DB, "accept_admin", "accept_admin", "172.18.0.2", "999")
SCHEMA = "c01r1_0123456789ab"


def _script_text() -> str:
    path = _accept_path("D02BC01_ACCEPTANCE_SCRIPT", ROOT / SCRIPT_REL)
    return path.read_text(encoding="ascii")


def _quant_dir() -> Path:
    return _accept_path("D02BC01_FRONTEND_QUANT_DIR",
                        ROOT / "frontend/src/modules/quant")


def _runtime_text() -> str:
    return (_accept_path("D02BC01_FRONTEND_TESTS_DIR",
                         ROOT / "frontend/tests")
            / "quant-gate.runtime.test.mjs").read_text()


# Task 1 wiring: QuantLab begins (blocks+clears) synchronously on
# request start / fund / model switch, passes the abort signal,
# and only the session may apply a response/error to gate state.
def test_c01r1p2_frontend_async_gate_wiring():
    q = _quant_dir()
    lab = (q / "QuantLab.vue").read_text()
    gate_ts = (q / "gate.ts").read_text()
    assert "new ForecastGateSession()" in lab
    assert "export class ForecastGateSession" in gate_ts
    assert "this.controller?.abort()" in gate_ts
    assert "token.seq === this.seq" in gate_ts
    assert "token.fundId === this.state.fundId" in gate_ts
    assert "token.modelKey === this.state.modelKey" in gate_ts
    # loadForecasts: begin+sync BEFORE the first await.
    block = lab[lab.index("async function loadForecasts"):]
    block = block[:block.index("function computeNavStats")]
    assert block.index("forecastSession.begin(") \
        < block.index("await api")
    assert block.index("syncForecastGateState()") \
        < block.index("await api")
    assert "{ signal: token.signal }" in block
    assert "forecastSession.applyResponse(" in block
    assert "forecastSession.applyError(token)" in block
    # Fund/model switches clear synchronously (flush:'sync').
    assert lab.count("{ flush: 'sync' }") == 2
    assert "watch(selectedFund" in lab and "watch(selectedModel" in lab
    # Refresh/request start invalidates; jobs/validation archive
    # reads never capture or overwrite the formal gate.
    assert "forecastSession.invalidate(); syncForecastGateState()" in lab
    assert "captureGate" not in lab
    assert "researchGate.value = captureGate" not in lab
    # Stale NAV/quote responses cannot overwrite the current fund;
    # historical NAV rendering itself is retained.
    assert "seq !== navSeq" in lab and "seq !== quoteSeq" in lab
    assert "historyPath" in lab and "navSeries" in lab
    # Runtime regression executes the A->B->late-A race for real.
    rt = _runtime_text()
    for token in ("new gate.ForecastGateSession()", "respA", "respB",
                  "fund-B", "tA.signal.aborted",
                  "final: still BLOCKED", "navHistory"):
        assert token in rt, token


# Task 1 matrix: only ALLOWED + formal_research_eligible=true
# allows; UNKNOWN/PENDING/missing/contradictory all BLOCKED, and
# a blocked current response discards its forecast payload.
def test_c01r1p2_frontend_gate_state_matrix():
    gate_ts = (_quant_dir() / "gate.ts").read_text()
    assert "gate.gate_status === 'ALLOWED'" in gate_ts
    assert "gate.formal_research_eligible === true" in gate_ts
    # The old permissive form (UNKNOWN+eligible => allowed) is gone.
    assert "gate_status === 'BLOCKED' ||" not in gate_ts
    assert "isFormalBlocked(gate, quantEnabled)" in gate_ts
    assert "this.state.forecasts = []" in gate_ts
    rt = _runtime_text()
    for token in ("'UNKNOWN'", "'PENDING'", "'ALLOWED_NON_FORMAL'",
                  "gate_status: 'BLOCKED', formal_research_eligible: true",
                  "gate_status: 'ALLOWED', formal_research_eligible: false",
                  "current gate must block", "stale error ignored",
                  "model switch"):
        assert token in rt, token


class _FakeResult:
    def __init__(self, row):
        self._row = row

    def one(self):
        return self._row


class _FakeConn:
    def __init__(self, engine, index):
        self.engine = engine
        self.index = index

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.engine.closed += 1
        return False

    def execute(self, sql):
        text = str(sql)
        self.engine.sql.append(text)
        if "current_database()" in text:
            rows = self.engine.rows
            return _FakeResult(rows[min(self.index, len(rows) - 1)])
        if text.startswith("CREATE SCHEMA") \
                and self.engine.fail_create:
            raise RuntimeError("create schema failed (simulated)")
        if text.startswith("DROP SCHEMA") and self.engine.fail_drop:
            raise RuntimeError("drop schema failed (simulated)")
        return _FakeResult(None)

    def commit(self):
        self.engine.commits += 1
        if self.engine.fail_commit:
            raise RuntimeError("commit failed (simulated)")


class _FakeEngine:
    """Counting simulation of the engine/connection surface the
    isolated-schema helper uses; records every SQL statement."""

    def __init__(self, rows, *, fail_create=False, fail_drop=False,
                 fail_commit=False):
        self.rows = rows
        self.fail_create = fail_create
        self.fail_drop = fail_drop
        self.fail_commit = fail_commit
        self.sql = []
        self.connects = 0
        self.closed = 0
        self.commits = 0
        self.disposed = 0
        self.scoped_options = None

    def connect(self):
        conn = _FakeConn(self, self.connects)
        self.connects += 1
        return conn

    def execution_options(self, **kw):
        self.scoped_options = kw
        return self

    def dispose(self):
        self.disposed += 1

    def count(self, prefix):
        return sum(1 for s in self.sql if s.startswith(prefix))

    def identity_queries(self):
        return sum(1 for s in self.sql if "current_database()" in s)


def _run_fake(engine, body=None):
    with _isolated_pg_schema(
            PG_URL, schema=SCHEMA, expected_system_id="999",
            engine_factory=lambda url: engine) as scoped:
        assert scoped is engine
        if body is not None:
            body()


# Task 2: identity mismatch (db / user / session_user / instance
# identifier / non-TCP) => CREATE=0 and DROP=0, connection freed,
# and no cleanup connection is even opened.
def test_c01r1p2_pg_identity_failure_no_ddl_counts():
    bad_rows = {
        "database": ("business_db", "accept_admin", "accept_admin",
                     "172.18.0.2", "999"),
        "user": (PG_DB, "business_user", "business_user",
                 "172.18.0.2", "999"),
        "session_user": (PG_DB, "accept_admin", "business_user",
                         "172.18.0.2", "999"),
        "system_identifier": (PG_DB, "accept_admin", "accept_admin",
                              "172.18.0.2", "424242"),
        "not_tcp": (PG_DB, "accept_admin", "accept_admin",
                    None, "999"),
    }
    for label, row in bad_rows.items():
        engine = _FakeEngine([row])
        with pytest.raises(AssertionError):
            _run_fake(engine)
        assert engine.count("CREATE SCHEMA") == 0, label
        assert engine.count("DROP SCHEMA") == 0, label
        assert engine.connects == 1, label  # no cleanup connection
        assert engine.closed == 1, label
        assert engine.disposed == 1, label


# Task 2: schema creation failure (statement or commit) is never
# "cleaned up": DROP=0, connection still released.
def test_c01r1p2_pg_schema_create_failure_no_cleanup():
    for kwargs in ({"fail_create": True}, {"fail_commit": True}):
        engine = _FakeEngine([GOOD_ROW], **kwargs)
        with pytest.raises(RuntimeError):
            _run_fake(engine)
        assert engine.count("CREATE SCHEMA") == 1, kwargs
        assert engine.count("DROP SCHEMA") == 0, kwargs
        assert engine.connects == 1, kwargs
        assert engine.closed == 1, kwargs
        assert engine.disposed == 1, kwargs


# Task 2: a legitimate isolated instance cleans up ONLY this
# run's successfully created schema, after re-verifying identity
# on the cleanup connection; body/drop failures still release.
def test_c01r1p2_pg_legit_cleanup_only_created_schema():
    engine = _FakeEngine([GOOD_ROW, GOOD_ROW])
    _run_fake(engine)
    assert engine.count("CREATE SCHEMA") == 1
    assert engine.count("DROP SCHEMA") == 1
    assert f'CREATE SCHEMA "{SCHEMA}"' in engine.sql
    assert f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE' in engine.sql
    assert engine.identity_queries() == 2  # create + cleanup re-verify
    assert engine.scoped_options == {
        "schema_translate_map": {None: SCHEMA}}
    assert engine.closed == 2 and engine.disposed == 1
    # Body failure after successful create: still only this schema.
    engine = _FakeEngine([GOOD_ROW, GOOD_ROW])

    def boom():
        raise ValueError("body failed (simulated)")

    with pytest.raises(ValueError):
        _run_fake(engine, body=boom)
    assert engine.count("DROP SCHEMA") == 1
    assert engine.disposed == 1
    # Identity changed before cleanup: re-verification refuses DROP.
    changed = (PG_DB, "accept_admin", "accept_admin",
               "172.18.0.9", "424242")
    engine = _FakeEngine([GOOD_ROW, changed])
    with pytest.raises(AssertionError):
        _run_fake(engine)
    assert engine.count("CREATE SCHEMA") == 1
    assert engine.count("DROP SCHEMA") == 0
    assert engine.closed == 2 and engine.disposed == 1
    # DROP itself fails: engine still disposed.
    engine = _FakeEngine([GOOD_ROW, GOOD_ROW], fail_drop=True)
    with pytest.raises(RuntimeError):
        _run_fake(engine)
    assert engine.count("DROP SCHEMA") == 1
    assert engine.disposed == 1


# Task 2: external PG needs the complete per-run identity
# credentials; the isolated name pattern alone never passes, and
# the real test contains no direct DDL outside the safe helper.
def test_c01r1p2_external_pg_requires_full_credentials():
    full = {"D02BC01_PG_TEST_URL": PG_URL,
            "D02BC01_PG_EXPECTED_HOST":
                "d02bc01-pg-20261219200100-123456",
            "D02BC01_PG_EXPECTED_DB": PG_DB,
            "D02BC01_PG_EXPECTED_USER": "accept_admin",
            "D02BC01_PG_EXPECTED_SYSTEM_ID": "999"}
    url, exp = _external_pg_credentials(full)
    assert url == PG_URL and exp["SYSTEM_ID"] == "999"
    assert _assert_isolated_pg_url(
        url, expected_host=exp["HOST"], expected_db=exp["DB"],
        expected_user=exp["USER"]) == PG_URL
    # Name-pattern-only URL (no credentials): refused.
    with pytest.raises(AssertionError):
        _external_pg_credentials({"D02BC01_PG_TEST_URL": PG_URL})
    with pytest.raises(AssertionError):  # legacy B06 URL likewise
        _external_pg_credentials({"D02B06_PG_TEST_URL": PG_URL})
    for missing in ("HOST", "DB", "USER", "SYSTEM_ID"):
        env = dict(full)
        del env["D02BC01_PG_EXPECTED_" + missing]
        with pytest.raises(AssertionError):
            _external_pg_credentials(env)
        env["D02BC01_PG_EXPECTED_" + missing] = ""
        with pytest.raises(AssertionError):
            _external_pg_credentials(env)
    assert _external_pg_credentials({}) == (None, {})
    # Expected-identity mismatch at the URL layer also refuses.
    for kw in ({"expected_host": "d02bc01-pg-20261219200100-999999"},
               {"expected_db": "d02bc01_accept_999999_tests"},
               {"expected_user": "business_user"}):
        with pytest.raises(AssertionError):
            _assert_isolated_pg_url(PG_URL, **kw)
    # The real PG test delegates all DDL to the safe helper.
    src = inspect.getsource(_pg_gate_real)
    assert "_external_pg_credentials(os.environ)" in src
    assert "_isolated_pg_schema(" in src
    assert "CREATE SCHEMA" not in src and "DROP SCHEMA" not in src
    # No whole-database destructive op anywhere in the C01 chain.
    here = Path(__file__).parent
    chain = _script_text() + "".join(
        (here / f).read_text() for f in (
            "test_quant2_d02bc01_research_gate.py",
            "test_quant2_d02bc01_r1_gate.py",
            "test_quant2_d02bc01_r1p1_gate.py",
            "test_quant2_d02bc01_r1p2_gate.py"))
    for pattern in (r"(?i)\bDROP\s+DATABASE\b", r"\.drop_all\s*\(",
                    r"(?i)\bTRUNCATE\b", r"(?i)\bDROP\s+TABLE\b"):
        assert not re.search(pattern, chain), pattern


# Acceptance script: R1-P2 stage, 92+20+9+6+7=134 required nodes,
# R1-P2 test file in the manifest required list.
def test_c01r1p2_script_nodes_and_stage():
    s = _script_text()
    assert s.startswith("# D02-B-C01 / D02-B-C01-R1-P2")
    nodes = re.findall(r'"(tests/[^"]+::\w+)"', s)
    assert len(nodes) == len(set(nodes)) == 134
    assert len([n for n in nodes if "d02b06" in n]) == 92
    assert len([n for n in nodes if "d02bc01_research" in n]) == 20
    assert len([n for n in nodes if "d02bc01_r1_gate" in n]) == 9
    assert len([n for n in nodes if "d02bc01_r1p1" in n]) == 6
    mine = [n for n in nodes if "d02bc01_r1p2" in n]
    actual = {f"tests/test_quant2_d02bc01_r1p2_gate.py::{n}"
              for n in re.findall(r"^def (test_\w+)",
                                  Path(__file__).read_text(), re.M)}
    assert set(mine) == actual and len(mine) == 7
    assert "exactly 134 required D02-B-C01 nodes" in s
    assert '"backend/tests/test_quant2_d02bc01_r1p2_gate.py"' in s
    assert "0025_quant2_d02b06_quality" in s
