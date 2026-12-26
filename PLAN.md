# Project Plan

## Approved scope

Build a persistent AI powered customer support ticketing system that a junior developer can explain and maintain. Use synthetic demo data only.

- Customers log in, create tickets with subject, description, category and priority, view and reply to their own tickets, and follow status and history.
- Support agents log in, view all tickets, assign tickets to agents, update status, reply, view history, and use a dashboard with counts by status, priority and assignee.
- Statuses: `Open`, `In Progress`, `Resolved`, `Closed`.
- Seed two customer and two agent accounts for demonstration and access-control checks.
- AI enhancement: an agent may request a suggested response based on the ticket conversation. Show it as an editable suggestion; the agent must review and send it. AI failure must not block manual replies.
- Optional only if time remains: AI ticket summary and category/priority suggestions.

Excluded: RAG, LangGraph, Redis, microservices, WebSockets, registration, password recovery, internal notes and email notifications.

## Frozen technology stack

- Frontend: React, Vite and Tailwind CSS; avoid complex state libraries.
- Backend: FastAPI and Pydantic.
- Storage: SQLite and SQLAlchemy.
- Authentication: JWT in a short lived HttpOnly cookie, password hashing and CSRF protection; no refresh-token system.
- AI: OpenRouter, called directly from the server through the OpenAI-compatible Python SDK without orchestration. The API key, base URL, and model are configured in the backend environment.
- Tests and workflow: Pytest, Codex, Git and GitHub.

## Architecture

Use a modular monolith. The browser uses the React UI, which calls the FastAPI REST API; FastAPI persists data in SQLite and makes server-side OpenRouter calls through the OpenAI-compatible SDK for the optional response draft. Use a Vite proxy during development for cookie handling.

Modules: authentication, tickets, replies, history, dashboard and AI service. Enforce authorization in every relevant backend endpoint, including ticket history and AI requests.

## Database schema

Use foreign keys and validate status and priority values. Store each ticket change and its history record in the same database transaction.

| Table | Fields |
| --- | --- |
| `users` | `id`, `name`, `email`, `password_hash`, `role` |
| `tickets` | `id`, `customer_id`, nullable `assignee_id`, `subject`, `description`, `category`, `priority`, `status`, `created_at`, `updated_at` |
| `ticket_messages` | `id`, `ticket_id`, `sender_id`, `message`, `created_at` |
| `ticket_history` | `id`, `ticket_id`, `changed_by`, `field`, `old_value`, `new_value`, `created_at` |

## Implementation phases

Build each feature end to end. Work one phase at a time and review changes, run relevant tests, fix and understand issues, and commit before starting another phase.

| Phase | Target | Completion gate |
| --- | ---: | --- |
| 1. Planning and setup | 20 min | Repository, dependencies, models and instructions are ready. |
| 2. Authentication | 40 min | Seeded logins and role checks work. |
| 3. Ticket management | 80 min | Create, view, assign and update tickets through the UI. |
| 4. Replies and history | 45 min | Conversation and persisted change history work. |
| 5. Dashboard and polish | 45 min | Counts are accurate and UI is consistent. |
| 6. Core testing | 50 min | Main workflows and permissions are verified. |
| 7. AI integration | 35 min | Editable AI draft works and failure is handled. |
| 8. Documentation | 45 min | README, screenshots, repository and demo are ready. |

Target is 360 minutes (6 hours) plus 2 hours contingency, not a guarantee. If core functionality is not working after Phase 6, use the AI phase time for fixes. Attempt deployment only after local submission is ready.

## Completion criteria

- Customer login and ticket creation work; each customer is restricted to their own tickets, replies and history.
- Customers cannot use agent-only actions. Agents can assign tickets to valid agents and set every supported status.
- Customers and agents can exchange replies. Ticket changes appear in history and data survives restart.
- Dashboard counts match stored records. Invalid inputs are rejected and errors are handled.
- If implemented, AI drafts are editable, never sent automatically, and AI failure does not break core operations.
- Secrets stay server-side and out of source control; cookie and CSRF protections are tested.
- README provides prerequisites, setup, environment variables, database setup, run instructions, demo accounts, AI tools and limitations.
- Submission includes source repository and screenshots or short recording. Document tools used, architecture, schema, assumptions and limitations. Provide a live URL if deployed, otherwise verified local run instructions.

## Source document discrepancies

- The original challenge mentions agent comments and says internal notes need clear separation if implemented. The approved plan explicitly excludes internal notes. This plan uses customer-visible replies only.
- The system design PDF describes the AI response flow but does not expose schema fields in readable text. The database schema above follows the approved plan's explicit table definitions.
- Supplied reference documents are `docs/Final_Project_Plan.pdf`, `docs/system_design.pdf`, and `docs/agents and customers.docx`, plus the root challenge DOCX. These documents are references; no source document was changed.

