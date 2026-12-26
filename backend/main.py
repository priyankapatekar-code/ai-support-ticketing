from contextlib import asynccontextmanager
from pathlib import Path
import secrets
import os
from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
try:
    from openai import OpenAI, OpenAIError
except ImportError:  # Keep core ticketing available if the optional SDK is not installed yet.
    OpenAI = None

    class OpenAIError(Exception):
        pass
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from auth import (
    AUTH_COOKIE_NAME,
    ACCESS_TOKEN_MINUTES,
    CSRF_COOKIE_NAME,
    create_access_token,
    get_current_user,
    get_jwt_secret,
    hash_password,
    require_csrf,
    require_role,
    verify_password,
)
from database import SessionLocal, get_db, init_db
from models import Ticket, TicketHistory, TicketMessage, User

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


class TicketCreateRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=10000)
    category: str = Field(min_length=1, max_length=100)
    priority: str = Field(pattern="^(Low|Medium|High)$")

    @field_validator("subject", "description", "category")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value


class TicketAssignmentRequest(BaseModel):
    assignee_id: int = Field(gt=0)


class TicketStatusRequest(BaseModel):
    status: str = Field(pattern="^(Open|In Progress|Resolved|Closed)$")


class TicketMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=10000)

    @field_validator("message")
    @classmethod
    def trim_message(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message cannot be blank")
        return value


def ticket_data(ticket: Ticket) -> dict[str, object]:
    return {
        "id": ticket.id,
        "customer_id": ticket.customer_id,
        "customer_name": ticket.customer.name,
        "assignee_id": ticket.assignee_id,
        "assignee_name": ticket.assignee.name if ticket.assignee else None,
        "subject": ticket.subject,
        "description": ticket.description,
        "category": ticket.category,
        "priority": ticket.priority,
        "status": ticket.status,
        "created_at": ticket.created_at,
        "updated_at": ticket.updated_at,
    }


def ticket_detail_data(ticket: Ticket, db: Session) -> dict[str, object]:
    data = ticket_data(ticket)
    messages = db.scalars(
        select(TicketMessage)
        .where(TicketMessage.ticket_id == ticket.id)
        .order_by(TicketMessage.created_at, TicketMessage.id)
    ).all()
    history = db.scalars(
        select(TicketHistory)
        .where(TicketHistory.ticket_id == ticket.id)
        .order_by(TicketHistory.created_at, TicketHistory.id)
    ).all()
    data["messages"] = [
        {
            "id": message.id,
            "sender_id": message.sender_id,
            "sender_name": message.sender.name,
            "message": message.message,
            "created_at": message.created_at,
        }
        for message in messages
    ]
    data["history"] = [
        {
            "id": entry.id,
            "changed_by": entry.changed_by,
            "changed_by_name": entry.changed_by_user.name,
            "field": entry.field,
            "old_value": entry.old_value,
            "new_value": entry.new_value,
            "created_at": entry.created_at,
        }
        for entry in history
    ]
    return data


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
    # Fail before opening or creating the local database if auth is misconfigured.
    get_jwt_secret()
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


@app.get("/api/customer/tickets")
def customer_tickets(
    user: Annotated[User, Depends(require_role("customer"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, object]]:
    tickets = db.scalars(
        select(Ticket).where(Ticket.customer_id == user.id).order_by(Ticket.updated_at.desc(), Ticket.id.desc())
    ).all()
    return [ticket_data(ticket) for ticket in tickets]


@app.post("/api/customer/tickets", status_code=status.HTTP_201_CREATED)
def create_ticket(
    payload: TicketCreateRequest,
    request: Request,
    user: Annotated[User, Depends(require_role("customer"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    require_csrf(request)
    ticket = Ticket(
        customer_id=user.id,
        subject=payload.subject,
        description=payload.description,
        category=payload.category,
        priority=payload.priority,
        status="Open",
    )
    db.add(ticket)
    db.flush()
    db.add(TicketHistory(ticket_id=ticket.id, changed_by=user.id, field="status", old_value=None, new_value="Open"))
    db.commit()
    db.refresh(ticket)
    return ticket_detail_data(ticket, db)


@app.get("/api/customer/tickets/{ticket_id}")
def customer_ticket_detail(
    ticket_id: int,
    user: Annotated[User, Depends(require_role("customer"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id, Ticket.customer_id == user.id))
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    return ticket_detail_data(ticket, db)


@app.post("/api/customer/tickets/{ticket_id}/messages", status_code=status.HTTP_201_CREATED)
def customer_reply(
    ticket_id: int,
    payload: TicketMessageRequest,
    request: Request,
    user: Annotated[User, Depends(require_role("customer"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    require_csrf(request)
    ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id, Ticket.customer_id == user.id))
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    message = TicketMessage(ticket_id=ticket.id, sender_id=user.id, message=payload.message)
    db.add(message)
    ticket.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(message)
    return {
        "id": message.id,
        "sender_id": message.sender_id,
        "sender_name": user.name,
        "message": message.message,
        "created_at": message.created_at,
    }


@app.post("/api/agent/tickets/{ticket_id}/messages", status_code=status.HTTP_201_CREATED)
def agent_reply(
    ticket_id: int,
    payload: TicketMessageRequest,
    request: Request,
    user: Annotated[User, Depends(require_role("agent"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    require_csrf(request)
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    message = TicketMessage(ticket_id=ticket.id, sender_id=user.id, message=payload.message)
    db.add(message)
    ticket.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(message)
    return {
        "id": message.id,
        "sender_id": message.sender_id,
        "sender_name": user.name,
        "message": message.message,
        "created_at": message.created_at,
    }


@app.get("/api/agent/tickets")
def agent_tickets(
    _user: Annotated[User, Depends(require_role("agent"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, object]]:
    tickets = db.scalars(select(Ticket).order_by(Ticket.updated_at.desc(), Ticket.id.desc())).all()
    return [ticket_data(ticket) for ticket in tickets]


@app.get("/api/agent/tickets/{ticket_id}")
def agent_ticket_detail(
    ticket_id: int,
    _user: Annotated[User, Depends(require_role("agent"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    return ticket_detail_data(ticket, db)


@app.get("/api/agent/agents")
def available_agents(
    _user: Annotated[User, Depends(require_role("agent"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, str | int]]:
    agents = db.scalars(select(User).where(User.role == "agent").order_by(User.name)).all()
    return [public_user(agent) for agent in agents]


@app.get("/api/agent/dashboard")
def agent_dashboard(
    _user: Annotated[User, Depends(require_role("agent"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    status_counts = dict(db.execute(
        select(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status)
    ).all())
    priority_counts = dict(db.execute(
        select(Ticket.priority, func.count(Ticket.id)).group_by(Ticket.priority)
    ).all())
    assignee_counts = db.execute(
        select(User.id, User.name, func.count(Ticket.id))
        .outerjoin(Ticket, Ticket.assignee_id == User.id)
        .where(User.role == "agent")
        .group_by(User.id, User.name)
        .order_by(User.name)
    ).all()
    unassigned_count = db.scalar(
        select(func.count(Ticket.id)).where(Ticket.assignee_id.is_(None))
    ) or 0

    by_status = [
        {"status": value, "count": status_counts.get(value, 0)}
        for value in ("Open", "In Progress", "Resolved", "Closed")
    ]
    by_priority = [
        {"priority": value, "count": priority_counts.get(value, 0)}
        for value in ("Low", "Medium", "High")
    ]
    by_assignee = [
        {"assignee_id": agent_id, "assignee_name": name, "count": count}
        for agent_id, name, count in assignee_counts
    ]
    by_assignee.append({"assignee_id": None, "assignee_name": "Unassigned", "count": unassigned_count})

    return {
        "total_tickets": sum(item["count"] for item in by_status),
        "by_status": by_status,
        "by_priority": by_priority,
        "by_assignee": by_assignee,
    }


@app.patch("/api/agent/tickets/{ticket_id}/assignment")
def assign_ticket(
    ticket_id: int,
    payload: TicketAssignmentRequest,
    request: Request,
    user: Annotated[User, Depends(require_role("agent"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    require_csrf(request)
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    assignee = db.get(User, payload.assignee_id)
    if assignee is None or assignee.role != "agent":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Assignee must be a support agent")
    old_assignee_id = ticket.assignee_id
    if old_assignee_id != assignee.id:
        ticket.assignee_id = assignee.id
        ticket.updated_at = datetime.now(timezone.utc)
        db.add(TicketHistory(
            ticket_id=ticket.id,
            changed_by=user.id,
            field="assignee_id",
            old_value=str(old_assignee_id) if old_assignee_id is not None else None,
            new_value=str(assignee.id),
        ))
    db.commit()
    db.refresh(ticket)
    return ticket_data(ticket)


@app.patch("/api/agent/tickets/{ticket_id}/status")
def update_ticket_status(
    ticket_id: int,
    payload: TicketStatusRequest,
    request: Request,
    user: Annotated[User, Depends(require_role("agent"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    require_csrf(request)
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    old_status = ticket.status
    if old_status != payload.status:
        ticket.status = payload.status
        ticket.updated_at = datetime.now(timezone.utc)
        db.add(TicketHistory(
            ticket_id=ticket.id,
            changed_by=user.id,
            field="status",
            old_value=old_status,
            new_value=payload.status,
        ))
    db.commit()
    db.refresh(ticket)
    return ticket_data(ticket)


@app.post("/api/agent/tickets/{ticket_id}/ai-response")
def generate_ai_response(
    ticket_id: int,
    request: Request,
    _user: Annotated[User, Depends(require_role("agent"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    require_csrf(request)
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")

    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI suggestions are unavailable because OPENROUTER_API_KEY is not configured. You can still send a manual reply.",
        )
    if OpenAI is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI suggestions are unavailable because the OpenAI SDK is not installed. You can still send a manual reply.",
        )

    messages = db.scalars(
        select(TicketMessage)
        .where(TicketMessage.ticket_id == ticket.id)
        .order_by(TicketMessage.created_at, TicketMessage.id)
    ).all()
    conversation = "\n".join(f"{message.sender.name}: {message.message}" for message in messages)
    context = (
        f"Ticket subject: {ticket.subject}\n"
        f"Ticket description: {ticket.description}\n"
        f"Conversation:\n{conversation or '(No replies yet)'}"
    )

    try:
        client = OpenAI(
            api_key=api_key,
            base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
            timeout=20.0,
            max_retries=0,
        )
        result = client.chat.completions.create(
            model=os.getenv("OPENROUTER_MODEL", "openrouter/free"),
            max_tokens=1000,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Draft a concise, empathetic public support reply based only on the provided ticket. "
                        "Do not claim that refunds, replacements, investigations, or other actions have been "
                        "completed unless the conversation explicitly says so. If key details are missing, "
                        "ask a useful follow-up question. Return only the suggested reply."
                    ),
                },
                {"role": "user", "content": context},
            ],
        )
        suggestion = result.choices[0].message.content if result.choices else None
        if not suggestion or not suggestion.strip():
            raise OpenAIError("The AI returned an empty suggestion")
    except OpenAIError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI suggestions are temporarily unavailable. You can still send a manual reply.",
        ) from exc

    return {"suggestion": suggestion.strip()}


# Serve the built React app in production, while leaving API-only local
# development available when the frontend has not been built yet.
FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
FRONTEND_INDEX = FRONTEND_DIST / "index.html"

if FRONTEND_INDEX.is_file():
    frontend_assets = FRONTEND_DIST / "assets"
    if frontend_assets.is_dir():
        app.mount(
            "/assets",
            StaticFiles(directory=frontend_assets),
            name="frontend-assets",
        )

    @app.get("/", include_in_schema=False)
    def frontend_root() -> FileResponse:
        return FileResponse(FRONTEND_INDEX)

    @app.get("/{frontend_path:path}", include_in_schema=False)
    def frontend_route(frontend_path: str) -> FileResponse:
        if frontend_path == "api" or frontend_path.startswith("api/"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")

        resolved_dist = FRONTEND_DIST.resolve()
        requested_file = (FRONTEND_DIST / frontend_path).resolve()
        if not requested_file.is_relative_to(resolved_dist):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
        if requested_file.is_file():
            return FileResponse(requested_file)

        # Missing file-like paths (including absent assets) should stay 404s;
        # extensionless paths are handled by the React client after refresh.
        if Path(frontend_path).suffix:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
        return FileResponse(FRONTEND_INDEX)
