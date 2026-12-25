from contextlib import asynccontextmanager
import secrets
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth import (
    AUTH_COOKIE_NAME,
    ACCESS_TOKEN_MINUTES,
    CSRF_COOKIE_NAME,
    create_access_token,
    get_current_user,
    hash_password,
    require_csrf,
    require_role,
    verify_password,
)
from database import SessionLocal, get_db, init_db
from models import User

DEMO_ACCOUNTS = (
    ("Avery Customer", "avery@example.test", "CustomerPass123!", "customer"),
    ("Jordan Customer", "jordan@example.test", "CustomerPass123!", "customer"),
    ("Casey Agent", "casey.agent@example.test", "AgentPass123!", "agent"),
    ("Morgan Agent", "morgan.agent@example.test", "AgentPass123!", "agent"),
)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if "@" not in normalized or "." not in normalized.rsplit("@", 1)[-1]:
            raise ValueError("Enter a valid email address")
        return normalized


def seed_demo_users() -> None:
    """Create the four documented demo accounts once, without resetting passwords."""
    with SessionLocal() as db:
        for name, email, password, role in DEMO_ACCOUNTS:
            existing_user = db.scalar(select(User).where(User.email == email))
            if existing_user is None:
                db.add(User(name=name, email=email, password_hash=hash_password(password), role=role))
        db.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    seed_demo_users()
    yield


app = FastAPI(title="Support Ticketing API", lifespan=lifespan)


def cookie_is_secure() -> bool:
    # Local Vite and FastAPI development use HTTP. Set COOKIE_SECURE=true behind HTTPS.
    import os

    return os.getenv("COOKIE_SECURE", "false").lower() == "true"


def public_user(user: User) -> dict[str, str | int]:
    return {"id": user.id, "name": user.name, "email": user.email, "role": user.role}


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/auth/csrf")
def get_csrf_token(response: Response) -> dict[str, str]:
    token = secrets.token_urlsafe(32)
    response.set_cookie(
        CSRF_COOKIE_NAME,
        token,
        httponly=False,
        secure=cookie_is_secure(),
        samesite="lax",
        path="/",
    )
    return {"csrf_token": token}


@app.post("/api/auth/login")
def login(
    credentials: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str | int]:
    require_csrf(request)
    user = db.scalar(select(User).where(User.email == credentials.email))
    if user is None or not verify_password(credentials.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email or password is incorrect")

    response.set_cookie(
        AUTH_COOKIE_NAME,
        create_access_token(user),
        httponly=True,
        secure=cookie_is_secure(),
        samesite="lax",
        max_age=ACCESS_TOKEN_MINUTES * 60,
        path="/",
    )
    return public_user(user)


@app.post("/api/auth/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    require_csrf(request)
    response.delete_cookie(AUTH_COOKIE_NAME, httponly=True, secure=cookie_is_secure(), samesite="lax", path="/")
    return {"message": "Logged out"}


@app.get("/api/auth/me")
def current_user(user: Annotated[User, Depends(get_current_user)]) -> dict[str, str | int]:
    return public_user(user)


@app.get("/api/customer/placeholder")
def customer_placeholder(
    user: Annotated[User, Depends(require_role("customer"))],
) -> dict[str, str]:
    return {"message": f"Welcome, {user.name}. Customer ticket features arrive in Phase 3."}


@app.get("/api/agent/placeholder")
def agent_placeholder(
    user: Annotated[User, Depends(require_role("agent"))],
) -> dict[str, str]:
    return {"message": f"Welcome, {user.name}. Agent ticket features arrive in Phase 3."}
