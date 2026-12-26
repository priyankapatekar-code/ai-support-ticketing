# AI-Powered Customer Support Ticketing System

A local demo application for customer support workflows. Customers create and follow their own tickets; agents manage tickets, exchange public replies, review ticket history, and request editable AI reply suggestions.

## Features

- Customer and agent sign-in with backend role checks and customer ticket ownership enforcement.
- Ticket creation, assignment, status updates, public replies, timestamps, and persisted change history.
- Agent dashboard counts by status, priority, and assignee.
- Optional OpenRouter-powered response suggestions. Suggestions are editable and never sent automatically; manual replies work without AI.

## Technology and architecture

- **Frontend:** React, Vite, Tailwind CSS
- **Backend:** FastAPI, Pydantic, SQLAlchemy
- **Database:** SQLite
- **Authentication:** short-lived JWT in an HttpOnly cookie, password hashing, and CSRF protection
- **AI:** OpenAI-compatible Python SDK calling OpenRouter from the backend

The React app calls the FastAPI REST API. Vite proxies `/api` to FastAPI during local development. FastAPI handles authentication and authorization, ticket workflows, database access, and server-side AI requests.

SQLite tables:

| Table | Purpose |
| --- | --- |
| `users` | Customer and agent accounts with password hashes and roles |
| `tickets` | Ticket content, customer, optional agent assignee, status, priority, and timestamps |
| `ticket_messages` | Public customer and agent replies |
| `ticket_history` | Ticket creation, assignment, and status changes with actor and timestamp |

Foreign keys link tickets, replies, history, and users. Ticket changes and their history records are saved together.

## Prerequisites

- Python and `pip`
- Node.js and npm
- PowerShell on Windows (the provided backend launcher is `backend/run_local.ps1`)

## Installation and run

From the repository root, prepare the backend:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
cd ..
```

Start FastAPI in the first PowerShell window:

```powershell
.\backend\run_local.ps1
```

In a second PowerShell window, start Vite:

```powershell
cd frontend
npm ci
npm run dev
```

Open the local URL printed by Vite. On first backend startup, the launcher creates `backend/.env` with a random JWT secret if the file does not exist. FastAPI creates `backend/support_tickets.db` tables and seeds missing demo accounts on startup; it does not reset existing database records.

## Environment variables

Set backend variables in the private `backend/.env` file. The launcher loads it into the backend process. `.env` files are ignored by Git; do not commit or share real secrets.

| Variable | Required | Purpose / default |
| --- | --- | --- |
| `JWT_SECRET_KEY` | Yes | Signing secret, at least 32 bytes. The local launcher generates one if absent. |
| `COOKIE_SECURE` | No | `false` for local HTTP; set to `true` when served over HTTPS. |
| `OPENROUTER_API_KEY` | Only for AI suggestions | OpenRouter API key; keep it on the server. Without it, AI suggestions return unavailable and manual replies still work. |
| `OPENROUTER_BASE_URL` | No | OpenRouter API base URL; defaults to `https://openrouter.ai/api/v1`. |
| `OPENROUTER_MODEL` | No | Model identifier; defaults to `openrouter/free`. |

## Synthetic demo accounts

These seeded accounts and passwords are for local demonstration only.

| Role | Email | Password |
| --- | --- | --- |
| Customer | `avery@example.test` | `CustomerPass123!` |
| Customer | `jordan@example.test` | `CustomerPass123!` |
| Agent | `casey.agent@example.test` | `AgentPass123!` |
| Agent | `morgan.agent@example.test` | `AgentPass123!` |

## Checks

Run backend tests from `backend`:

```powershell
python -m pytest -q
```

Build the frontend from `frontend`:

```powershell
npm run build
```

## AI tools

- **Codex:** AI-assisted coding and documentation support during development.
- **OpenRouter:** runtime provider for agent response suggestions, accessed by the backend through the OpenAI-compatible SDK. The selected model is configurable with `OPENROUTER_MODEL`.

## Assumptions and limitations

- All demo users and ticket content are synthetic. Demo credentials are public and must not be reused for real accounts.
- Only customer-visible replies are supported; internal notes and email notifications are not implemented.
- AI response suggestions are the only AI feature. Ticket summaries and category or priority suggestions are not implemented.
- The application is documented for local development. No deployed URL is provided.
- SQLite is used for this demo; no production deployment, backup, or scaling configuration is included.
