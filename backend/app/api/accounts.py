from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from app.database import get_db
from app.models import Account, HoldingEntry, User, UserSession
from app.schemas import AccountCreate, AccountOut

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.get("", response_model=list[AccountOut])
def list_accounts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return list(db.scalars(select(Account).where(Account.user_id == user.id).order_by(Account.created_at.desc())))


@router.post("", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
def create_account(
    payload: AccountCreate,
    user: User = Depends(get_current_user),
    _csrf: UserSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    account = Account(user_id=user.id, **payload.model_dump())
    db.add(account)
    db.commit()
    db.refresh(account)
    return account


@router.patch("/{account_id}", response_model=AccountOut)
def update_account(
    account_id: str,
    payload: AccountCreate,
    user: User = Depends(get_current_user),
    _csrf: UserSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    account = db.scalar(select(Account).where(Account.id == account_id, Account.user_id == user.id).with_for_update())
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if account.currency != payload.currency and db.scalar(
        select(HoldingEntry.id).where(HoldingEntry.account_id == account.id).limit(1)
    ):
        raise HTTPException(409, "账户已有持仓，不能修改币种")
    for key, value in payload.model_dump().items():
        setattr(account, key, value)
    db.commit()
    db.refresh(account)
    return account


@router.delete("/{account_id}", status_code=204)
def delete_account(
    account_id: str,
    user: User = Depends(get_current_user),
    _csrf: UserSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    account = db.scalar(select(Account).where(Account.id == account_id, Account.user_id == user.id).with_for_update())
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if db.scalar(select(HoldingEntry.id).where(HoldingEntry.account_id == account.id).limit(1)):
        raise HTTPException(409, "账户已有持仓，不能删除")
    db.delete(account)
    db.commit()
