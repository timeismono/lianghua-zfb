from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    id: str
    username: str


class AccountCreate(BaseModel):
    platform: str = Field(min_length=1, max_length=40)
    account_label: str = Field(min_length=1, max_length=80)
    currency: str = Field(default="CNY", pattern="^[a-zA-Z]{3}$")
    status: str = Field(default="active", pattern="^(active|inactive)$")

    @field_validator("platform", "account_label")
    @classmethod
    def trim_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.strip().upper()


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    platform: str
    account_label: str
    currency: str
    status: str
    created_at: datetime


class FundCreate(BaseModel):
    market: str = Field(min_length=1, max_length=24)
    code: str = Field(min_length=1, max_length=32)
    share_class: str = Field(default="DEFAULT", min_length=1, max_length=24)
    name: str = Field(min_length=1, max_length=160)
    fund_type: str = Field(default="unknown", min_length=1, max_length=40)
    currency: str = Field(default="CNY", pattern="^[a-zA-Z]{3}$")

    @field_validator("market", "code", "share_class", "name", "fund_type")
    @classmethod
    def trim_values(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @field_validator("market", "share_class", "currency")
    @classmethod
    def uppercase_codes(cls, value: str) -> str:
        return value.strip().upper()


class FundOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    market: str
    code: str
    share_class: str
    name: str
    fund_type: str
    currency: str
    created_at: datetime
