import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main
from auth import hash_password
from database import Base, get_db
from models import Ticket, TicketHistory, User


@pytest.fixture
def ticket_client(monkeypatch):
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
        db.add_all([
            User(name="Customer One", email="customer1@example.test", password_hash=hash_password("customer-pass"), role="customer"),
            User(name="Customer Two", email="customer2@example.test", password_hash=hash_password("customer-pass"), role="customer"),
            User(name="Agent One", email="agent1@example.test", password_hash=hash_password("agent-pass"), role="agent"),
            User(name="Agent Two", email="agent2@example.test", password_hash=hash_password("agent-pass"), role="agent"),
        ])
        db.commit()

    main.app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "seed_demo_users", lambda: None)
    with TestClient(main.app) as client:
        yield client, TestingSession
    main.app.dependency_overrides.clear()
    test_engine.dispose()


def csrf_headers(client):
    token = client.get("/api/auth/csrf").json()["csrf_token"]
    return {"X-CSRF-Token": token}


def login(client, email, password):
    return client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers=csrf_headers(client),
    )


def create_ticket(client, **overrides):
    payload = {
        "subject": "Cannot access my account",
        "description": "The sign in page rejects my password.",
        "category": "Account",
        "priority": "High",
    }
    payload.update(overrides)
    return client.post("/api/customer/tickets", json=payload, headers=csrf_headers(client))


def test_customer_ticket_creation_persists_open_ticket_and_history(ticket_client):
    client, TestingSession = ticket_client
    assert login(client, "customer1@example.test", "customer-pass").status_code == 200

    response = create_ticket(client)

    assert response.status_code == 201
    ticket_id = response.json()["id"]
    assert response.json()["status"] == "Open"
    assert response.json()["assignee_id"] is None
    with TestingSession() as db:
        ticket = db.get(Ticket, ticket_id)
        history = db.scalars(select(TicketHistory).where(TicketHistory.ticket_id == ticket_id)).all()
        assert ticket.customer_id == 1
        assert ticket.subject == "Cannot access my account"
        assert ticket.created_at is not None and ticket.updated_at is not None
        assert [(item.field, item.old_value, item.new_value) for item in history] == [("status", None, "Open")]


def test_customers_only_list_and_open_their_own_tickets(ticket_client):
    client, _TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")
    first_ticket = create_ticket(client).json()

    client.cookies.clear()
    login(client, "customer2@example.test", "customer-pass")
    assert client.get("/api/customer/tickets").json() == []
    assert client.get(f"/api/customer/tickets/{first_ticket['id']}").status_code == 404
    assert client.get("/api/agent/tickets").status_code == 403
    assert client.patch(
        f"/api/agent/tickets/{first_ticket['id']}/status",
        json={"status": "Closed"},
        headers=csrf_headers(client),
    ).status_code == 403


def test_agents_can_view_every_ticket_and_list_assignable_agents(ticket_client):
    client, _TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")
    first = create_ticket(client).json()
    client.cookies.clear()
    login(client, "customer2@example.test", "customer-pass")
    second = create_ticket(client, subject="Billing question").json()

    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")
    assert {ticket["id"] for ticket in client.get("/api/agent/tickets").json()} == {first["id"], second["id"]}
    assert client.get(f"/api/agent/tickets/{first['id']}").json()["customer_name"] == "Customer One"
    assert {agent["email"] for agent in client.get("/api/agent/agents").json()} == {
        "agent1@example.test", "agent2@example.test"
    }


def test_agent_assignments_only_accept_support_agents_and_record_history(ticket_client):
    client, TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")
    ticket = create_ticket(client).json()
    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")
    path = f"/api/agent/tickets/{ticket['id']}/assignment"

    assert client.patch(path, json={"assignee_id": 2}, headers=csrf_headers(client)).status_code == 422
    assert client.patch(path, json={"assignee_id": 999}, headers=csrf_headers(client)).status_code == 422
    response = client.patch(path, json={"assignee_id": 4}, headers=csrf_headers(client))
    assert response.status_code == 200
    assert response.json()["assignee_name"] == "Agent Two"
    assert client.patch(path, json={"assignee_id": 3}, headers=csrf_headers(client)).status_code == 200

    with TestingSession() as db:
        rows = db.scalars(
            select(TicketHistory).where(TicketHistory.ticket_id == ticket["id"], TicketHistory.field == "assignee_id")
        ).all()
        assert [(row.old_value, row.new_value) for row in rows] == [(None, "4"), ("4", "3")]
        persisted = db.get(Ticket, ticket["id"])
        assert persisted.assignee_id == 3 and persisted.updated_at is not None


@pytest.mark.parametrize("ticket_status", ["Open", "In Progress", "Resolved", "Closed"])
def test_agent_can_set_each_supported_status_with_history(ticket_client, ticket_status):
    client, TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")
    ticket = create_ticket(client).json()
    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")

    response = client.patch(
        f"/api/agent/tickets/{ticket['id']}/status",
        json={"status": ticket_status},
        headers=csrf_headers(client),
    )
    assert response.status_code == 200
    assert response.json()["status"] == ticket_status
    with TestingSession() as db:
        stored = db.get(Ticket, ticket["id"])
        assert stored.status == ticket_status
        if ticket_status != "Open":
            assert db.scalar(select(TicketHistory).where(
                TicketHistory.ticket_id == ticket["id"],
                TicketHistory.field == "status",
                TicketHistory.new_value == ticket_status,
            )) is not None


@pytest.mark.parametrize("payload", [
    {"subject": " ", "description": "details", "category": "Account", "priority": "High"},
    {"subject": "subject", "description": "details", "category": "Account", "priority": "Urgent"},
    {"subject": "subject", "description": "details", "category": "Account"},
])
def test_invalid_ticket_creation_inputs_are_rejected(ticket_client, payload):
    client, _TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")
    response = client.post("/api/customer/tickets", json=payload, headers=csrf_headers(client))
    assert response.status_code == 422


def test_missing_tickets_and_invalid_status_are_rejected(ticket_client):
    client, _TestingSession = ticket_client
    login(client, "agent1@example.test", "agent-pass")
    assert client.get("/api/agent/tickets/999").status_code == 404
    assert client.patch(
        "/api/agent/tickets/999/status", json={"status": "Closed"}, headers=csrf_headers(client)
    ).status_code == 404

    login(client, "customer1@example.test", "customer-pass")
    ticket = create_ticket(client).json()
    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")
    response = client.patch(
        f"/api/agent/tickets/{ticket['id']}/status",
        json={"status": "Waiting"},
        headers=csrf_headers(client),
    )
    assert response.status_code == 422


def test_all_ticket_mutations_require_csrf_and_unauthenticated_access_is_rejected(ticket_client):
    client, _TestingSession = ticket_client
    assert client.get("/api/customer/tickets").status_code == 401
    assert client.post("/api/customer/tickets", json={}).status_code == 401
    login(client, "customer1@example.test", "customer-pass")
    response = create_ticket(client)
    ticket_id = response.json()["id"]
    assert client.post(
        "/api/customer/tickets",
        json={"subject": "x", "description": "y", "category": "z", "priority": "Low"},
    ).status_code == 403
    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")
    assert client.patch(f"/api/agent/tickets/{ticket_id}/assignment", json={"assignee_id": 4}).status_code == 403
    assert client.patch(f"/api/agent/tickets/{ticket_id}/status", json={"status": "Closed"}).status_code == 403

