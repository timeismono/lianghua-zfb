from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User, UserSession
from app.rate_limit import login_limiter
from app.schemas import LoginIn, UserOut
from app.security import digest_secret, hash_password, new_secret, session_expiry, verify_password
from app.api.deps import get_current_session, get_current_user, require_csrf

router = APIRouter(prefix="/auth", tags=["auth"])
SESSION_COOKIE = "pfm_session"
CSRF_COOKIE = "pfm_csrf"


def _cookie_options() -> dict:
    return {"httponly": True, "secure": settings.cookie_secure, "samesite": "strict", "path": "/"}


@router.post("/login", response_model=UserOut)
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    if not login_limiter.allowed(client_ip):
        raise HTTPException(status_code=429, detail="Too many login attempts; try again later")

    user = db.scalar(select(User).where(User.username == payload.username.strip()))
    if user is None or not user.is_active or not verify_password(user.password_hash, payload.password):
        login_limiter.record_failure(client_ip)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")

    login_limiter.clear(client_ip)
    raw_session = new_secret()
    raw_csrf = new_secret()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=digest_secret(raw_session),
            csrf_hash=digest_secret(raw_csrf),
            expires_at=session_expiry(),
        )
    )
    db.commit()
    cookie = _cookie_options()
    response.set_cookie(SESSION_COOKIE, raw_session, max_age=settings.session_ttl_hours * 3600, **cookie)
    response.set_cookie(CSRF_COOKIE, raw_csrf, httponly=False, max_age=settings.session_ttl_hours * 3600,
                        secure=settings.cookie_secure, samesite="strict", path="/")
    return UserOut(id=user.id, username=user.username)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut(id=user.id, username=user.username)


@router.post("/logout", status_code=204)
def logout(
    response: Response,
    session: UserSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    session.revoked_at = datetime.now(timezone.utc)
    db.add(session)
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/", secure=settings.cookie_secure, httponly=True, samesite="strict")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=settings.cookie_secure, httponly=False, samesite="strict")
    return None
