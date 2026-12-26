# Coding Guidelines

## General rules

- Follow `PLAN.md` and the supplied approved project plan. Keep the frozen stack and modular monolith.
- Keep code simple, readable and suitable for a junior developer. Prefer small functions and clear names; avoid unnecessary abstractions and dependencies.
- Use synthetic data only. Never put secrets in frontend code or commit them.
- Validate inputs with Pydantic and handle errors clearly. Enforce permissions in the backend on every relevant endpoint; hiding UI controls is not authorization.
- Use the defined SQLite schema and foreign keys. Record ticket changes and history in the same transaction.
- Keep customer replies public. Do not add internal notes, notifications, registration, password reset, RAG, LangGraph, Redis, microservices or WebSockets.
- Keep OpenRouter calls on the server through the OpenAI-compatible SDK. Label generated text as a suggestion; never auto-send it. Manual replies must work when AI is unavailable.
- Preserve JWT short lived HttpOnly cookie authentication, password hashing and CSRF protection. Do not add refresh tokens.

## Testing requirements

- Use Pytest. Add or update relevant tests as each feature is implemented and run them before marking a phase complete.
- Verify customer ownership boundaries for tickets, replies and history, and reject customer attempts at agent actions.
- Verify agent assignment and all supported status changes, reply exchange, persisted history, and dashboard counts.
- Check invalid inputs, error handling, persistence after restart, and authentication cookie and CSRF protections.
- If AI is implemented, verify drafts are editable and not sent automatically, and simulate AI failure while confirming manual replies still work.
- Do not claim a feature is complete when it is only a mock-up. State unimplemented features and limitations.

## Phase-by-phase rules

1. **Planning and setup:** prepare repository, dependencies, models and project instructions. Do not build later-phase features.
2. **Authentication:** implement seeded demo accounts, login and backend role checks. Verify both customer and agent access.
3. **Ticket management:** implement customer create/view and agent list/assignment/status updates through the UI and API.
4. **Replies and history:** implement public conversation and persisted history for ticket changes with transactional writes.
5. **Dashboard and polish:** implement real status, priority and assignee counts; refine UI consistency.
6. **Core testing:** verify main workflows, permissions, validation, persistence and security checks. If core work is failing, spend the next phase's time fixing it.
7. **AI integration:** only after core work is functional, implement the server-side editable response suggestion and graceful failure path. Add summary or classification only if time remains.
8. **Documentation:** finish README, screenshots or recording, repository and demo details, and document tools, architecture, schema, assumptions and limitations.

For each phase, first explain intended changes and affected files, then implement only that phase. Review changes, run relevant tests, fix and understand failures, and commit before proceeding. Do not proceed to the next phase without approval. Deployment is attempted only after the local submission is ready.
