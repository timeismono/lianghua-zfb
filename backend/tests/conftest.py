import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Account, User
from app.security import hash_password


@pytest.fixture()
def db_session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(engine)
    with TestingSession() as db:
        db.add(User(username="owner", password_hash=hash_password("CorrectHorseBattery!2026")))
        other = User(username="other", password_hash=hash_password("OtherPassword!2026"))
        db.add(other)
        db.flush()
        db.add(Account(user_id=other.id, platform="manual", account_label="Other user's account", currency="CNY", status="active"))
        db.commit()
    yield TestingSession
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def client(db_session_factory):
    def override_get_db():
        with db_session_factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def other_account_id(db_session_factory):
    with db_session_factory() as db:
        return db.query(Account.id).filter(Account.account_label == "Other user's account").one()[0]


def login(client: TestClient):
    response = client.post("/api/v1/auth/login", json={"username": "owner", "password": "CorrectHorseBattery!2026"})
    assert response.status_code == 200
    return response
