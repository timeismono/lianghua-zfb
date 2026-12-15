from datetime import datetime, timezone

from fastapi import Cookie, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User, UserSession
from app.security import constant_time_equal, digest_secret


def get_current_session(
    pfm_session: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> UserSession:
    if not pfm_session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    session = db.scalar(select(UserSession).where(UserSession.token_hash == digest_secret(pfm_session)))
    expires_at = session.expires_at if session is not None else None
    # SQLite test fixtures may return naive datetimes even when timezone=True.
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if (
        session is None
        or session.revoked_at is not None
        or expires_at <= datetime.now(timezone.utc)
        or not session.user.is_active
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session is invalid or expired")
    return session


def get_current_user(session: UserSession = Depends(get_current_session)) -> User:
    return session.user


def require_csrf(
    session: UserSession = Depends(get_current_session),
    pfm_csrf: str | None = Cookie(default=None),
    x_csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> UserSession:
    if not pfm_csrf or not x_csrf_token or not constant_time_equal(pfm_csrf, x_csrf_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed")
    if not constant_time_equal(digest_secret(pfm_csrf), session.csrf_hash):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed")
    return session
