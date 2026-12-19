"""D02-B-C01 shared API gate dependencies.

Research/governance writes require login + CSRF + operator allowlist
(reused B05/B06 lists, union; empty = nobody, fail-closed) on top of
their feature switches. Formal research additionally hits the
service-layer gate, which no identity can bypass.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException

from app.api.deps import require_csrf
from app.models import User
from ..services import research_gate_service as gate


def require_operator(session=Depends(require_csrf)) -> User:
    if not gate.is_operator(session.user.username):
        raise HTTPException(
            status_code=403,
            detail={"gate_status": "BLOCKED",
                    "reason_codes": ["OPERATOR_PERMISSION_REQUIRED"],
                    "rule_version": gate.RULE_VERSION})
    return session.user


def blocked_http(exc: gate.ResearchGateBlocked) -> HTTPException:
    return HTTPException(status_code=403, detail=exc.gate)
