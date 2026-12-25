from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main
from auth import AUTH_COOKIE_NAME, CSRF_COOKIE_NAME, get_jwt_secret, hash_password
from database import Base, get_db
from models import User


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-secret-long-enough-for-tests")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    test_engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    TestingSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(test_engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    with TestingSession() as db:
        db.add_all(
            [
                User(name="Customer One", email="customer@example.test", password_hash=hash_password("customer-pass"), role="customer"),
                User(name="Agent One", email="agent@example.test", password_hash=hash_password("agent-pass"), role="agent"),
            ]
        )
        db.commit()

    main.app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "seed_demo_users", lambda: None)
    with TestClient(main.app) as test_client:
        yield test_client
    main.app.dependency_overrides.clear()
    test_engine.dispose()


def csrf_headers(client):
    response = client.get("/api/auth/csrf")
    assert response.status_code == 200
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def login(client, email="customer@example.test", password="customer-pass"):
    headers = csrf_headers(client)
    return client.post("/api/auth/login", json={"email": email, "password": password}, headers=headers)


def test_valid_login_sets_short_lived_http_only_cookie_and_current_user(client):
    response = login(client)
    assert response.status_code == 200
    assert response.json()["role"] == "customer"
    cookie = response.cookies.get(AUTH_COOKIE_NAME)
    assert cookie
    set_cookie = response.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "max-age=900" in set_cookie
    assert "secure" not in set_cookie
    assert client.get("/api/auth/me").json()["email"] == "customer@example.test"


@pytest.mark.parametrize("email,password", [("customer@example.test", "wrong"), ("missing@example.test", "anything")])
def test_invalid_credentials_are_rejected(client, email, password):
    response = login(client, email, password)
    assert response.status_code == 401
    assert AUTH_COOKIE_NAME not in client.cookies


def test_login_requires_matching_csrf_cookie_and_header(client):
    response = client.post(
        "/api/auth/login",
        json={"email": "customer@example.test", "password": "customer-pass"},
    )
    assert response.status_code == 403

    csrf_headers(client)
    response = client.post(
        "/api/auth/login",
        json={"email": "customer@example.test", "password": "customer-pass"},
        headers={"X-CSRF-Token": "wrong-token"},
    )
    assert response.status_code == 403


def test_missing_and_expired_jwts_are_rejected(client, monkeypatch):
    assert client.get("/api/auth/me").status_code == 401
    expired_token = jwt.encode(
        {"sub": "1", "role": "customer", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        "test-only-secret-long-enough-for-tests",
        algorithm="HS256",
    )
    client.cookies.set(AUTH_COOKIE_NAME, expired_token)
    assert client.get("/api/auth/me").status_code == 401


def test_backend_role_restrictions_apply_to_ticket_routes(client):
    assert login(client).status_code == 200
    assert client.get("/api/customer/tickets").status_code == 200
    assert client.get("/api/agent/tickets").status_code == 403

    client.cookies.clear()
    assert login(client, "agent@example.test", "agent-pass").status_code == 200
    assert client.get("/api/agent/tickets").status_code == 200
    assert client.get("/api/customer/tickets").status_code == 403


def test_logout_requires_csrf_and_clears_authentication_cookie(client):
    assert login(client).status_code == 200
    response = client.post("/api/auth/logout")
    assert response.status_code == 403

    headers = {"X-CSRF-Token": client.cookies.get(CSRF_COOKIE_NAME)}
    response = client.post("/api/auth/logout", headers=headers)
    assert response.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_csrf_cookie_is_readable_but_same_site(client):
    response = client.get("/api/auth/csrf")
    set_cookie = response.headers["set-cookie"].lower()
    assert CSRF_COOKIE_NAME in set_cookie
    assert "samesite=lax" in set_cookie
    assert "httponly" not in set_cookie


def test_demo_account_seeding_is_idempotent(monkeypatch):
    test_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestingSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(test_engine)
    monkeypatch.setattr(main, "SessionLocal", TestingSession)

    main.seed_demo_users()
    main.seed_demo_users()

    with TestingSession() as db:
        users = db.query(User).order_by(User.email).all()
        assert len(users) == 4
        assert sum(user.role == "customer" for user in users) == 2
        assert sum(user.role == "agent" for user in users) == 2
        assert all(user.password_hash.startswith("pbkdf2_sha256$") for user in users)
    test_engine.dispose()


@pytest.mark.parametrize("secret", [None, "too-short"])
def test_jwt_secret_rejects_missing_or_weak_configuration(monkeypatch, secret):
    if secret is None:
        monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
        expected_message = "must be set"
    else:
        monkeypatch.setenv("JWT_SECRET_KEY", secret)
        expected_message = "at least 32 bytes"

    with pytest.raises(RuntimeError, match=expected_message):
        get_jwt_secret()


def test_app_fails_before_database_initialization_when_jwt_secret_is_missing(monkeypatch):
    initialized = False

    def mark_initialized():
        nonlocal initialized
        initialized = True

    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.setattr(main, "init_db", mark_initialized)

    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY must be set"):
        with TestClient(main.app):
            pass

    assert initialized is False
