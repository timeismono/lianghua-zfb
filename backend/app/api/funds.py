from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from app.database import get_db
from app.models import Fund, HoldingEntry, User, UserSession
from app.schemas import FundCreate, FundOut

router = APIRouter(prefix="/funds", tags=["funds"])


@router.get("", response_model=list[FundOut])
def list_funds(_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return list(db.scalars(select(Fund).order_by(Fund.market, Fund.code, Fund.share_class)))


@router.post("", response_model=FundOut, status_code=status.HTTP_201_CREATED)
def create_fund(
    payload: FundCreate,
    _user: User = Depends(get_current_user),
    _csrf: UserSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    fund = Fund(**payload.model_dump())
    db.add(fund)
    return _save_fund(db, fund)


def _save_fund(db: Session, fund: Fund) -> Fund:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Fund identity already exists") from None
    db.refresh(fund)
    return fund


def _get_fund_for_update(db: Session, fund_id: str) -> Fund:
    fund = db.get(Fund, fund_id, with_for_update=True)
    if fund is None:
        raise HTTPException(status_code=404, detail="Fund not found")
    return fund


@router.put("/{fund_id}", response_model=FundOut)
def update_fund(
    fund_id: str,
    payload: FundCreate,
    _user: User = Depends(get_current_user),
    _csrf: UserSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    fund = _get_fund_for_update(db, fund_id)
    if any(getattr(fund, key) != getattr(payload, key) for key in ("market", "code", "share_class", "currency")) and db.scalar(
        select(HoldingEntry.id).where(HoldingEntry.fund_id == fund.id).limit(1)
    ):
        raise HTTPException(409, "已有持仓，不能修改基金身份或币种")
    for field, value in payload.model_dump().items():
        setattr(fund, field, value)
    return _save_fund(db, fund)


@router.delete("/{fund_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_fund(
    fund_id: str,
    _user: User = Depends(get_current_user),
    _csrf: UserSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    fund = _get_fund_for_update(db, fund_id)
    if db.scalar(select(HoldingEntry.id).where(HoldingEntry.fund_id == fund.id).limit(1)):
        raise HTTPException(409, "Fund is still referenced")
    try:
        db.delete(fund)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Fund is still referenced") from None
