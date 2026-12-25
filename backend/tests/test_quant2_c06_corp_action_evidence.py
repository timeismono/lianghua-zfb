"""C06 corporate-action official-original evidence binding.

Negative core: no fabricated sample originals, tampered hash
rejected, exact-domain whitelist, self-review refused, unreviewed
available_at None, transcription/third-party never official,
admissible always False (no self-grant, no D01 admission here).
"""
from __future__ import annotations

import base64
import hashlib
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.models import Quant2CorpActionEvidenceBinding
from app.quant2.services import corp_action_evidence_service as svc
from app.quant2.services import corporate_action_service as ca
from app.quant2.services.calendar_governance_service import (
    AuthenticatedPrincipal, REVIEWER_ROLE)
from tests.conftest import login

UTC = timezone.utc
T0 = datetime(2026, 12, 25, 3, 0, tzinfo=UTC)
SID = "CN_SZ:300750"
ORIGINAL = b"%PDF-synthetic-test-original-not-a-real-announcement"
SHA = hashlib.sha256(ORIGINAL).hexdigest()
SUBMITTER = AuthenticatedPrincipal("operator-a", True, "session")
REVIEWER = AuthenticatedPrincipal(
    "reviewer-b", True, "session", frozenset({REVIEWER_ROLE}))
ON = {"enabled": True, "_clock": lambda: T0}


def _event(db, sid=SID):
    ca.ingest_corporate_actions(
        db, sid, [{"announcement_date": date(2026, 8, 4),
                   "record_date": date(2026, 8, 7),
                   "ex_date": date(2026, 8, 10),
                   "implementation_date": date(2026, 8, 10),
                   "payment_date": date(2026, 8, 10),
                   "cash_amount": Decimal("14.11"),
                   "bonus_ratio": Decimal(0),
                   "capitalization_ratio": Decimal(0),
                   "split_ratio": Decimal(0),
                   "rights_ratio": Decimal(0),
                   "cash_unit": "CNY_PER_10_SHARES",
                   "ratio_unit": "PER_10_SHARES",
                   "event_subtype": "年度分红|synthetic",
                   "event_status": "IMPLEMENTED"}],
        source="akshare_cninfo_dividend",
        fetched_at=datetime(2026, 12, 18, 9, tzinfo=UTC))
    return ca.event_versions(db, sid)[0]


def _register(db, event, **kw):
    args = dict(corp_action_version_id=event.id,
                evidence_type="ORIGINAL_DOCUMENT",
                institution_code="CNINFO",
                announcement_no="2026-001-synthetic",
                source_url="https://www.cninfo.com.cn/new/disclosure/"
                           "detail?synthetic=1",
                original_bytes=ORIGINAL,
                published_at=datetime(2026, 8, 4, 10, tzinfo=UTC),
                published_evidence="announcement cover timestamp",
                submitter_context=SUBMITTER)
    args.update(kw)
    return svc.register_binding(db, **args, **ON)


def test_c06_switch_default_off_and_samples_pending_blocked(
        db_session_factory):
    assert settings.quant2_corp_action_evidence_enabled is False
    assert settings.corp_action_reviewer_usernames == ""
    with db_session_factory() as db:
        out = svc.sample_status(db)
        assert out["status"] == "BLOCKED"
        assert out["formal_research_status"] == "BLOCKED"
        assert out["model_weight"] == 0
        by_id = {i["security_id"]: i for i in out["items"]}
        assert set(by_id) == {"CN_SH:600519", "CN_SZ:000001",
                              "CN_SZ:300750"}
        for item in by_id.values():
            # official originals not obtained: nothing fabricated
            assert item["official_original_status"] == "PENDING"
            assert item["admission_status"] == "BLOCKED"
            assert item["announcement_no"] is None
            assert item["original_sha256"] is None
            assert item["admissible"] is False
        # 300750 deviation retained FAIL, tolerance not widened
        assert by_id["CN_SZ:300750"]["numeric_status"] == "FAIL"
        assert by_id["CN_SZ:300750"]["numeric_rel_diff"] == "2.34e-5"
        event = _event(db)
        with pytest.raises(svc.C06Disabled):
            svc.register_binding(
                db, corp_action_version_id=event.id,
                evidence_type="ORIGINAL_DOCUMENT",
                institution_code="CNINFO", announcement_no="x",
                source_url="https://www.cninfo.com.cn/x",
                original_bytes=ORIGINAL, submitter_context=SUBMITTER)


def test_c06_register_official_binding_pending_no_available(
        db_session_factory):
    with db_session_factory() as db:
        event = _event(db)
        out = _register(db, event)
        assert out["created"] is True
        assert out["review_status"] == "PENDING"
        assert out["available_at"] is None
        assert out["original_sha256"] == SHA  # server-computed
        assert out["official_source_bound"] is True
        assert out["institution_name"] == "巨潮资讯"
        assert out["first_observed_at"] == T0.isoformat()
        assert out["admissible"] is False
        assert out["authority_admitted"] is False
        assert out["qualification"]["AUTHORITY_ADMITTED"] is False
        assert out["event_raw_payload_hash"] == event.raw_payload_hash
        # PIT: pending never visible, even far in the future
        pit = svc.list_bindings(db, SID, cutoff=T0 + timedelta(days=365),
                                enabled=True)
        assert pit["items"] == []


def test_c06_tampered_hash_rejected_register_and_review(
        db_session_factory):
    with db_session_factory() as db:
        event = _event(db)
        with pytest.raises(ValueError, match="tampered"):
            _register(db, event, declared_sha256="0" * 64)
        out = _register(db, event)
        with pytest.raises(ValueError, match="tampered"):
            svc.review_binding(
                db, out["id"], decision="VERIFIED",
                original_bytes=b"tampered-bytes",
                reviewer_context=REVIEWER, **ON)
        rows = svc.list_bindings(db, SID, enabled=True)["items"]
        assert len(rows) == 1 and rows[0]["review_status"] == "PENDING"


def test_c06_domain_whitelist_exact(db_session_factory):
    with db_session_factory() as db:
        event = _event(db)
        for url in ("https://www.cninfo.com.cn.evil.example/x",
                    "https://evil-cninfo.com.cn/x",
                    "http://www.cninfo.com.cn/x",
                    "https://user:pw@www.cninfo.com.cn/x",
                    "https://www.sse.com.cn/x"):  # wrong for CNINFO
            with pytest.raises(ValueError, match="domain|https"):
                _register(db, event, source_url=url)
        # exchange institution for the wrong market
        with pytest.raises(ValueError, match="market_mismatch"):
            _register(db, event, institution_code="SSE",
                      source_url="https://www.sse.com.cn/x")
        # unregistered official claim
        with pytest.raises(ValueError, match="not_official"):
            _register(db, event, institution_code="SINA",
                      source_url="https://www.cninfo.com.cn/x")
        # correct exchange route for a Shenzhen security
        ok = _register(db, event, institution_code="SZSE",
                       announcement_no="szse-synthetic-1",
                       source_url="https://www.szse.cn/disclosure/x")
        assert ok["official_source_bound"] is True
        assert ok["institution_name"] == "深圳证券交易所"


def test_c06_self_review_and_role_separation(db_session_factory):
    with db_session_factory() as db:
        event = _event(db)
        out = _register(db, event)
        same = AuthenticatedPrincipal(
            " Operator-A ", True, "session", frozenset({REVIEWER_ROLE}))
        with pytest.raises(ValueError, match="differ_from_submitter"):
            svc.review_binding(db, out["id"], decision="VERIFIED",
                               original_bytes=ORIGINAL,
                               reviewer_context=same, **ON)
        no_role = AuthenticatedPrincipal("reviewer-b", True, "session")
        with pytest.raises(ValueError, match="reviewer_role_missing"):
            svc.review_binding(db, out["id"], decision="VERIFIED",
                               original_bytes=ORIGINAL,
                               reviewer_context=no_role, **ON)
        with pytest.raises(ValueError, match="authenticated_principal"):
            svc.review_binding(db, out["id"], decision="VERIFIED",
                               original_bytes=ORIGINAL,
                               reviewer_context="reviewer-b", **ON)
        with pytest.raises(ValueError, match="not_authenticated"):
            _register(db, event, announcement_no="other-1",
                      submitter_context="operator-a")


def test_c06_verified_available_max_and_strict_pit(db_session_factory):
    with db_session_factory() as db:
        event = _event(db)
        out = _register(db, event)
        review_at = T0 + timedelta(days=2)
        done = svc.review_binding(
            db, out["id"], decision="VERIFIED",
            original_bytes=ORIGINAL, reviewer_context=REVIEWER,
            enabled=True, _clock=lambda: review_at)
        assert done["review_status"] == "VERIFIED"
        assert done["available_at"] == review_at.isoformat()
        assert done["admissible"] is False
        assert done["formal_research_eligible"] is False
        # strict <: available_at == cutoff is not visible
        assert svc.list_bindings(db, SID, cutoff=review_at,
                                 enabled=True)["items"] == []
        visible = svc.list_bindings(
            db, SID, cutoff=review_at + timedelta(seconds=1),
            enabled=True)["items"]
        assert [i["id"] for i in visible] == [out["id"]]


def test_c06_transcription_never_upgrades_to_official(
        db_session_factory):
    with db_session_factory() as db:
        event = _event(db)
        with pytest.raises(ValueError, match="cannot_claim_official"):
            _register(db, event, evidence_type="STRUCTURED_TRANSCRIPTION",
                      institution_code="CNINFO",
                      institution_name="巨潮资讯")
        with pytest.raises(ValueError, match="cannot_claim_official"):
            _register(db, event, evidence_type="THIRD_PARTY_REFERENCE",
                      institution_code="AGGREGATOR",
                      institution_name="深圳证券交易所",
                      source_url="https://example.com/x")
        out = _register(
            db, event, evidence_type="STRUCTURED_TRANSCRIPTION",
            institution_code="AGGREGATOR", institution_name="聚合转录",
            announcement_no=None,
            source_url="https://example.com/transcription")
        assert out["official_source_bound"] is False
        done = svc.review_binding(
            db, out["id"], decision="VERIFIED",
            original_bytes=ORIGINAL, reviewer_context=REVIEWER,
            enabled=True, _clock=lambda: T0 + timedelta(days=1))
        # reviewed transcription is still not official / admissible
        assert done["official_source_bound"] is False
        assert done["qualification"]["OFFICIAL_SOURCE_BOUND"] is False
        assert done["admissible"] is False


def test_c06_idempotent_and_aba_revision_chain(db_session_factory):
    with db_session_factory() as db:
        event = _event(db)
        a1 = _register(db, event)
        again = _register(db, event)
        assert again["created"] is False and again["id"] == a1["id"]
        other = b"revised-original-bytes-synthetic"
        with pytest.raises(ValueError, match="revision_required"):
            _register(db, event, original_bytes=other)
        b = _register(db, event, original_bytes=other,
                      revision_of_id=a1["id"])
        assert b["version_seq"] == 2 and b["revision_of_id"] == a1["id"]
        # branching off a non-latest predecessor is refused
        with pytest.raises(ValueError, match="revision_required"):
            _register(db, event, original_bytes=b"branch",
                      revision_of_id=a1["id"])
        a2 = _register(db, event, revision_of_id=b["id"])
        assert a2["version_seq"] == 3
        assert a2["original_sha256"] == SHA  # A again, new row
        assert a2["id"] not in (a1["id"], b["id"])
        rows = svc.list_bindings(db, SID, enabled=True)["items"]
        assert [r["version_seq"] for r in rows] == [1, 2, 3]


def test_c06_hash_only_pending_review_requires_bytes(db_session_factory):
    with db_session_factory() as db:
        event = _event(db)
        out = _register(db, event, original_bytes=None,
                        declared_sha256=SHA)
        assert out["bytes_present"] is False
        assert out["available_at"] is None
        with pytest.raises(ValueError, match="requires_original_bytes"):
            svc.review_binding(db, out["id"], decision="VERIFIED",
                               reviewer_context=REVIEWER, **ON)
        done = svc.review_binding(
            db, out["id"], decision="VERIFIED",
            original_bytes=ORIGINAL, reviewer_context=REVIEWER,
            enabled=True, _clock=lambda: T0 + timedelta(hours=1))
        assert done["bytes_present"] is True
        assert done["admissible"] is False


def test_c06_rejected_terminal_and_review_conflict(db_session_factory):
    with db_session_factory() as db:
        event = _event(db)
        out = _register(db, event)
        done = svc.review_binding(
            db, out["id"], decision="REJECTED", note="not the original",
            reviewer_context=REVIEWER, enabled=True,
            _clock=lambda: T0 + timedelta(days=1))
        assert done["available_at"] is None
        repeat = svc.review_binding(
            db, out["id"], decision="REJECTED",
            reviewer_context=REVIEWER, enabled=True,
            _clock=lambda: T0 + timedelta(days=2))
        assert repeat["created"] is False
        with pytest.raises(ValueError, match="review_conflict"):
            svc.review_binding(
                db, out["id"], decision="VERIFIED",
                original_bytes=ORIGINAL, reviewer_context=REVIEWER,
                enabled=True, _clock=lambda: T0 + timedelta(days=2))


def test_c06_time_and_type_contracts(db_session_factory):
    with db_session_factory() as db:
        event = _event(db)
        with pytest.raises(ValueError, match="announcement_no_required"):
            _register(db, event, announcement_no=None)
        with pytest.raises(ValueError, match="dynamic_snapshot"):
            _register(db, event, evidence_type="DYNAMIC_PAGE_SNAPSHOT",
                      announcement_no=None)
        with pytest.raises(ValueError, match="published_evidence"):
            _register(db, event, published_evidence=None)
        with pytest.raises(ValueError, match="published_at_in_future"):
            _register(db, event,
                      published_at=T0 + timedelta(days=1))
        with pytest.raises(ValueError, match="claimed_first_observed"):
            _register(db, event,
                      claimed_first_observed_at=T0 + timedelta(days=1))
        with pytest.raises(ValueError, match="naive"):
            _register(db, event, published_at=datetime(2026, 8, 4, 10))
        with pytest.raises(ValueError, match="evidence_type"):
            _register(db, event, evidence_type="OFFICIAL-ish")
        with pytest.raises(ValueError, match="not_found"):
            _register(db, event, corp_action_version_id="missing")


def test_c06_db_checks_lock_admissible_and_separation(
        db_session_factory):
    with db_session_factory() as db:
        event = _event(db)
        out = _register(db, event)
        row = db.get(Quant2CorpActionEvidenceBinding, out["id"])
        row.admissible = True
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        row = db.get(Quant2CorpActionEvidenceBinding, out["id"])
        row.review_status = "VERIFIED"
        row.reviewed_by = row.submitted_by
        row.reviewed_at = T0
        row.available_at = T0
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_c06_migration_roundtrip_and_nonempty_downgrade_blocked(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    env = dict(os.environ,
               DATABASE_URL=f"sqlite:///{tmp_path}/c06.db")

    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "alembic", *args], cwd=backend,
            env=env, capture_output=True, text=True)

    assert run("upgrade", "head").returncode == 0
    out = run("current")
    assert "0031_quant2_c06_corp_ev" in out.stdout
    assert len("0031_quant2_c06_corp_ev") <= 32
    # empty downgrade to 0030 and back up: roundtrip
    assert run("downgrade", "0030_quant2_c07_c08").returncode == 0
    assert run("upgrade", "head").returncode == 0
    import sqlite3
    con = sqlite3.connect(tmp_path / "c06.db")
    con.execute(
        "INSERT INTO quant2_corporate_action_versions (id,security_id,"
        "market,code,event_type,event_status,cash_unit,cash_currency,"
        "ratio_unit,source,source_record_id,evidence_grade,"
        "available_at_basis,basis_level,time_precision,evidence_class,"
        "is_revision,verification_status,quality_status,version,"
        "raw_payload_hash,detail,created_at) VALUES ('ev1',"
        "'CN_SZ:300750','CN_SZ','300750','CASH_DIVIDEND','IMPLEMENTED',"
        "'UNKNOWN','UNKNOWN','UNKNOWN','synthetic','rec1','UNKNOWN',"
        "'UNKNOWN','D','UNKNOWN','D_UNKNOWN',0,'UNVERIFIED','UNKNOWN',"
        "'v1',?,'{}','2026-12-25 03:00:00')", (SHA,))
    con.execute(
        "INSERT INTO quant2_corp_action_evidence_bindings (id,"
        "binding_key,version_seq,corp_action_version_id,security_id,"
        "market,code,event_source_record_id,event_raw_payload_hash,"
        "evidence_type,institution_code,institution_name,"
        "announcement_no,source_url,source_host,original_sha256,"
        "bytes_present,official_source_bound,first_observed_at,"
        "submitted_by,review_status,admissible,"
        "formal_research_eligible,payload_hash,detail,created_at) "
        "VALUES ('b1',?,1,'ev1','CN_SZ:300750','CN_SZ','300750',"
        "'rec1',?,'ORIGINAL_DOCUMENT','CNINFO','x','2026-001',"
        "'https://www.cninfo.com.cn/x','www.cninfo.com.cn',?,1,1,"
        "'2026-12-25 03:00:00','operator-a','PENDING',0,0,?,'{}',"
        "'2026-12-25 03:00:00')", (SHA, SHA, SHA, SHA))
    con.commit(); con.close()
    assert run("downgrade", "0030_quant2_c07_c08").returncode != 0


def test_c06_api_gates(client, monkeypatch, db_session_factory):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(
        settings, "quant2_corp_action_evidence_enabled", False)
    assert client.get(
        "/api/v1/quant2/corporate-action/c06/status"
    ).status_code == 401
    login(client)
    r = client.get("/api/v1/quant2/corporate-action/c06/status")
    assert r.status_code == 200 and r.json()["status"] == "BLOCKED"
    with db_session_factory() as db:
        event_id = _event(db).id
    body = {"corp_action_version_id": event_id,
            "evidence_type": "ORIGINAL_DOCUMENT",
            "institution_code": "CNINFO",
            "announcement_no": "2026-001-synthetic",
            "source_url": "https://www.cninfo.com.cn/x",
            "original_bytes_b64":
                base64.b64encode(ORIGINAL).decode()}
    csrf = {"X-CSRF-Token": client.cookies.get("pfm_csrf")}
    # switch off -> 403 DISABLED (before operator check passes/fails
    # the write still cannot happen)
    r = client.post("/api/v1/quant2/corporate-action/c06/bindings",
                    json=body, headers=csrf)
    assert r.status_code == 403
    monkeypatch.setattr(
        settings, "quant2_corp_action_evidence_enabled", True)
    # operator allowlist empty = nobody (fail-closed)
    monkeypatch.setattr(settings, "cross_source_operator_usernames", "")
    monkeypatch.setattr(settings, "quality_operator_usernames", "")
    r = client.post("/api/v1/quant2/corporate-action/c06/bindings",
                    json=body, headers=csrf)
    assert r.status_code == 403
    monkeypatch.setattr(
        settings, "cross_source_operator_usernames", "owner")
    # no CSRF -> refused
    r = client.post("/api/v1/quant2/corporate-action/c06/bindings",
                    json=body)
    assert r.status_code in (401, 403)
    r = client.post("/api/v1/quant2/corporate-action/c06/bindings",
                    json=body, headers=csrf)
    assert r.status_code == 200, r.text
    binding_id = r.json()["id"]
    assert r.json()["available_at"] is None
    assert r.json()["admissible"] is False
    review = {"decision": "VERIFIED",
              "original_bytes_b64":
                  base64.b64encode(ORIGINAL).decode()}
    # reviewer allowlist empty = nobody
    monkeypatch.setattr(settings, "corp_action_reviewer_usernames", "")
    r = client.post(
        f"/api/v1/quant2/corporate-action/c06/bindings/"
        f"{binding_id}/review", json=review, headers=csrf)
    assert r.status_code == 403
    # submitter cannot review own binding even if allowlisted
    monkeypatch.setattr(
        settings, "corp_action_reviewer_usernames", "owner")
    r = client.post(
        f"/api/v1/quant2/corporate-action/c06/bindings/"
        f"{binding_id}/review", json=review, headers=csrf)
    assert r.status_code == 422
    assert "differ_from_submitter" in r.text
