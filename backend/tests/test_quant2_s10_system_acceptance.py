"""S10 system acceptance: derived statuses, never caller-injected,
aggregation never upgrades, switch default off, weights 0."""
import inspect

from app.config import settings
from app.quant2.services import system_acceptance_service as svc
from tests.conftest import login


def test_s10_switch_default_off_disabled():
    assert settings.quant2_system_acceptance_enabled is False
    out = svc.evaluate()
    assert out["status"] == "DISABLED"
    assert out["overall"] == "NOT_EVALUATED"
    assert out["checks"] == []


def test_s10_evaluate_takes_no_caller_status():
    assert list(inspect.signature(svc.evaluate).parameters) == []


def test_s10_overall_not_ready_while_blocked(monkeypatch):
    monkeypatch.setattr(settings, "quant2_system_acceptance_enabled", True)
    out = svc.evaluate()
    assert out["overall"] == "NOT_READY_FOR_FORMAL_USE"
    assert out["blocking_check"] is not None
    assert out["counts"]["BLOCKED"] >= 3
    assert out["layers"]["data"] == "BLOCKED"
    assert out["layers"]["research"] == "BLOCKED"
    assert out["model_weights"] == {"qlib": 0, "chronos": 0}
    assert out["gate"]["formal_research_eligible"] is False


def test_s10_engineering_pass_never_upgrades_data(monkeypatch):
    monkeypatch.setattr(settings, "quant2_system_acceptance_enabled", True)
    out = svc.evaluate()
    by_id = {c["id"]: c for c in out["checks"]}
    assert by_id["eng.sealed_stages"]["status"] == "PASS"
    assert by_id["data.cross_source_verified"]["status"] == "BLOCKED"
    assert by_id["data.coverage"]["status"] == "PARTIAL"
    assert by_id["research.news_labels"]["status"] == "NOT_RUN"
    assert out["overall"] != "READY"


def test_s10_live_switch_on_downgrades_safety(monkeypatch):
    monkeypatch.setattr(settings, "quant2_system_acceptance_enabled", True)
    monkeypatch.setattr(settings, "akshare_enabled", True)
    out = svc.evaluate()
    by_id = {c["id"]: c for c in out["checks"]}
    assert by_id["safety.switches_default_off"]["status"] == "PARTIAL"
    assert "akshare_enabled" in \
        by_id["safety.switches_default_off"]["detail"]


def test_s10_alembic_single_head_0030():
    heads = svc.alembic_heads()
    assert len(heads) == 1
    assert heads[0].startswith("0030")


def test_s10_api_master_off_404_and_switch_off_403(client, monkeypatch):
    login(client)
    monkeypatch.setattr(settings, "quant2_enabled", False)
    assert client.get(
        "/api/v1/quant2/system/acceptance").status_code == 404
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_system_acceptance_enabled", False)
    r = client.get("/api/v1/quant2/system/acceptance")
    assert r.status_code == 403
    assert r.json()["detail"]["status"] == "DISABLED"


def test_s10_api_evaluated_and_unauthenticated(client, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_system_acceptance_enabled", True)
    assert client.get(
        "/api/v1/quant2/system/acceptance").status_code == 401
    login(client)
    r = client.get("/api/v1/quant2/system/acceptance")
    assert r.status_code == 200
    body = r.json()
    assert body["overall"] == "NOT_READY_FOR_FORMAL_USE"
    assert body["model_weights"] == {"qlib": 0, "chronos": 0}
