import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main
from auth import hash_password
from database import Base, get_db
from models import Ticket, TicketHistory, TicketMessage, User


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


def test_category_input_is_trimmed_and_kept_as_free_text(ticket_client):
    client, _TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")

    response = create_ticket(client, category="  Account access  ")

    assert response.status_code == 201
    assert response.json()["category"] == "Account access"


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


def test_agent_dashboard_counts_status_priority_and_assignee_including_unassigned(ticket_client):
    client, _TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")
    first = create_ticket(client, priority="High").json()
    second = create_ticket(client, subject="Billing question", priority="Medium").json()
    client.cookies.clear()
    login(client, "customer2@example.test", "customer-pass")
    third = create_ticket(client, subject="Access issue", priority="High").json()

    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")
    headers = csrf_headers(client)
    client.patch(
        f"/api/agent/tickets/{first['id']}/assignment", json={"assignee_id": 3}, headers=headers
    )
    client.patch(
        f"/api/agent/tickets/{second['id']}/assignment", json={"assignee_id": 4}, headers=headers
    )
    client.patch(
        f"/api/agent/tickets/{second['id']}/status", json={"status": "In Progress"}, headers=headers
    )

    response = client.get("/api/agent/dashboard")

    assert response.status_code == 200
    assert response.json() == {
        "total_tickets": 3,
        "by_status": [
            {"status": "Open", "count": 2},
            {"status": "In Progress", "count": 1},
            {"status": "Resolved", "count": 0},
            {"status": "Closed", "count": 0},
        ],
        "by_priority": [
            {"priority": "Low", "count": 0},
            {"priority": "Medium", "count": 1},
            {"priority": "High", "count": 2},
        ],
        "by_assignee": [
            {"assignee_id": 3, "assignee_name": "Agent One", "count": 1},
            {"assignee_id": 4, "assignee_name": "Agent Two", "count": 1},
            {"assignee_id": None, "assignee_name": "Unassigned", "count": 1},
        ],
    }


def test_agent_dashboard_requires_agent_role(ticket_client):
    client, _TestingSession = ticket_client
    assert client.get("/api/agent/dashboard").status_code == 401
    login(client, "customer1@example.test", "customer-pass")
    assert client.get("/api/agent/dashboard").status_code == 403


def test_customer_and_agent_exchange_public_replies_in_chronological_order(ticket_client):
    client, TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")
    ticket = create_ticket(client).json()
    customer_reply = client.post(
        f"/api/customer/tickets/{ticket['id']}/messages",
        json={"message": "  More details here.  ", "sender_id": 3},
        headers=csrf_headers(client),
    )
    assert customer_reply.status_code == 201
    assert customer_reply.json()["message"] == "More details here."
    assert customer_reply.json()["sender_id"] == 1

    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")
    agent_reply = client.post(
        f"/api/agent/tickets/{ticket['id']}/messages",
        json={"message": "We are looking into this."},
        headers=csrf_headers(client),
    )
    assert agent_reply.status_code == 201
    detail = client.get(f"/api/agent/tickets/{ticket['id']}").json()
    assert [item["message"] for item in detail["messages"]] == [
        "More details here.", "We are looking into this."
    ]
    assert [item["sender_name"] for item in detail["messages"]] == ["Customer One", "Agent One"]
    assert detail["messages"] == sorted(detail["messages"], key=lambda item: (item["created_at"], item["id"]))
    with TestingSession() as db:
        rows = db.scalars(select(TicketMessage).where(TicketMessage.ticket_id == ticket["id"])).all()
        assert [(row.sender_id, row.message) for row in rows] == [
            (1, "More details here."), (3, "We are looking into this.")
        ]
        assert all(row.created_at is not None for row in rows)


def test_reply_permissions_empty_messages_and_csrf_are_enforced(ticket_client):
    client, _TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")
    ticket = create_ticket(client).json()
    customer_path = f"/api/customer/tickets/{ticket['id']}/messages"
    agent_path = f"/api/agent/tickets/{ticket['id']}/messages"
    assert client.post(customer_path, json={"message": " "}, headers=csrf_headers(client)).status_code == 422
    assert client.post(customer_path, json={"message": "no csrf"}).status_code == 403
    assert client.post(agent_path, json={"message": "wrong role"}, headers=csrf_headers(client)).status_code == 403

    client.cookies.clear()
    login(client, "customer2@example.test", "customer-pass")
    assert client.get(f"/api/customer/tickets/{ticket['id']}").status_code == 404
    assert client.post(customer_path, json={"message": "not mine"}, headers=csrf_headers(client)).status_code == 404

    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")
    assert client.post(agent_path, json={"message": " "}, headers=csrf_headers(client)).status_code == 422
    assert client.post("/api/agent/tickets/999/messages", json={"message": "missing"}, headers=csrf_headers(client)).status_code == 404


def test_history_detail_has_actor_and_stable_order_and_unchanged_values_do_not_duplicate(ticket_client):
    client, TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")
    ticket = create_ticket(client).json()
    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")
    status_path = f"/api/agent/tickets/{ticket['id']}/status"
    client.patch(status_path, json={"status": "Open"}, headers=csrf_headers(client))
    client.patch(status_path, json={"status": "In Progress"}, headers=csrf_headers(client))
    client.patch(f"/api/agent/tickets/{ticket['id']}/assignment", json={"assignee_id": 4}, headers=csrf_headers(client))
    detail = client.get(f"/api/agent/tickets/{ticket['id']}").json()
    assert detail["history"] == sorted(detail["history"], key=lambda item: (item["created_at"], item["id"]))
    assert [entry["field"] for entry in detail["history"]] == ["status", "status", "assignee_id"]
    assert all(entry["changed_by"] in (1, 3) and entry["changed_by_name"] for entry in detail["history"])
    assert all(entry["created_at"] for entry in detail["history"])
    with TestingSession() as db:
        status_rows = db.scalars(select(TicketHistory).where(
            TicketHistory.ticket_id == ticket["id"], TicketHistory.field == "status"
        )).all()
        assert [(row.old_value, row.new_value) for row in status_rows] == [(None, "Open"), ("Open", "In Progress")]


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


def test_agent_ticket_updates_keep_full_detail_available_after_summary_response(ticket_client):
    client, _TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")
    ticket = create_ticket(client).json()
    client.post(
        f"/api/customer/tickets/{ticket['id']}/messages",
        json={"message": "Please see my original reply."},
        headers=csrf_headers(client),
    )
    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")

    for expected_history_fields, (path, payload) in enumerate((
        ("assignment", {"assignee_id": 4}),
        ("status", {"status": "In Progress"}),
    ), start=1):
        response = client.patch(
            f"/api/agent/tickets/{ticket['id']}/{path}",
            json=payload,
            headers=csrf_headers(client),
        )
        assert response.status_code == 200
        assert "messages" not in response.json()
        assert "history" not in response.json()

        detail = client.get(f"/api/agent/tickets/{ticket['id']}").json()
        assert [message["message"] for message in detail["messages"]] == [
            "Please see my original reply."
        ]
        assert [entry["field"] for entry in detail["history"]] == (
            ["status", "assignee_id"]
            if expected_history_fields == 1
            else ["status", "assignee_id", "status"]
        )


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


def test_agent_ai_response_uses_ticket_and_conversation_without_saving_suggestion(ticket_client, monkeypatch):
    client, TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")
    ticket = create_ticket(client).json()
    client.post(
        f"/api/customer/tickets/{ticket['id']}/messages",
        json={"message": "I still cannot sign in."},
        headers=csrf_headers(client),
    )
    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("OPENROUTER_MODEL", "openrouter/free")
    captured = {}

    class FakeCompletions:
        def create(self, **kwargs):
            captured.update(kwargs)
            return type("Response", (), {"choices": [type("Choice", (), {
                "message": type("Message", (), {"content": "Please try signing in again."})()
            })()]})()

    class FakeOpenAI:
        def __init__(self, **kwargs):
            captured["client_options"] = kwargs
            self.chat = type("Chat", (), {"completions": FakeCompletions()})()

    monkeypatch.setattr(main, "OpenAI", FakeOpenAI)
    response = client.post(
        f"/api/agent/tickets/{ticket['id']}/ai-response", headers=csrf_headers(client)
    )

    assert response.status_code == 200
    assert response.json() == {"suggestion": "Please try signing in again."}
    prompt = captured["messages"][1]["content"]
    assert ticket["subject"] in prompt
    assert ticket["description"] in prompt
    assert "Customer One: I still cannot sign in." in prompt
    assert "Do not claim" in captured["messages"][0]["content"]
    assert captured["client_options"]["timeout"] == 20.0
    assert captured["client_options"]["base_url"] == "https://openrouter.ai/api/v1"
    assert captured["model"] == "openrouter/free"
    assert captured["max_tokens"] == 1000
    with TestingSession() as db:
        saved = db.scalars(select(TicketMessage).where(TicketMessage.ticket_id == ticket["id"])).all()
        assert [item.message for item in saved] == ["I still cannot sign in."]


def test_ai_response_is_agent_only_and_requires_csrf(ticket_client):
    client, _TestingSession = ticket_client
    path = "/api/agent/tickets/1/ai-response"
    assert client.post(path).status_code == 401
    login(client, "customer1@example.test", "customer-pass")
    assert client.post(path, headers=csrf_headers(client)).status_code == 403
    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")
    assert client.post(path).status_code == 403


def test_ai_response_handles_missing_key_and_manual_reply_still_works(ticket_client, monkeypatch):
    client, TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")
    ticket = create_ticket(client).json()
    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    response = client.post(
        f"/api/agent/tickets/{ticket['id']}/ai-response", headers=csrf_headers(client)
    )
    assert response.status_code == 503
    assert "manual reply" in response.json()["detail"]
    sent = client.post(
        f"/api/agent/tickets/{ticket['id']}/messages",
        json={"message": "I can help troubleshoot this."},
        headers=csrf_headers(client),
    )
    assert sent.status_code == 201
    with TestingSession() as db:
        assert db.scalar(select(TicketMessage).where(
            TicketMessage.ticket_id == ticket["id"], TicketMessage.message == "I can help troubleshoot this."
        )) is not None


def test_ai_response_handles_openai_failure(ticket_client, monkeypatch):
    client, _TestingSession = ticket_client
    login(client, "customer1@example.test", "customer-pass")
    ticket = create_ticket(client).json()
    client.cookies.clear()
    login(client, "agent1@example.test", "agent-pass")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    class FailingOpenAI:
        def __init__(self, **_kwargs):
            self.chat = type("Chat", (), {"completions": type("Completions", (), {
                "create": lambda *_args, **_kwargs: (_ for _ in ()).throw(main.OpenAIError("network down"))
            })()})()

    monkeypatch.setattr(main, "OpenAI", FailingOpenAI)
    response = client.post(
        f"/api/agent/tickets/{ticket['id']}/ai-response", headers=csrf_headers(client)
    )
    assert response.status_code == 503
    assert "manual reply" in response.json()["detail"]

