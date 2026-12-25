# Local development

The backend uses the SQLite database at `backend/support_tickets.db`. Startup creates missing tables and demo accounts without deleting or resetting existing records.

## First run

In PowerShell, create and activate the backend environment, then install its dependencies:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Start the backend from the repository root. The script creates `backend/.env` with a random JWT secret on first use, loads it into the server process, and keeps it out of Git through `.gitignore`:

```powershell
.\backend\run_local.ps1
```

In a second PowerShell window, install the locked frontend dependencies and start Vite:

```powershell
cd frontend
npm ci
npm run dev
```

Open the local URL printed by Vite. The frontend proxies `/api` requests to FastAPI on `127.0.0.1:8000`. Local HTTP uses `COOKIE_SECURE=false`; set it to `true` only when serving over HTTPS. The API refuses to start if `JWT_SECRET_KEY` is missing or shorter than 32 bytes. Keep the generated `backend/.env` private. Changing its secret invalidates existing login cookies but does not alter database records.

Demo accounts are listed on the sign-in page. For backend checks, run `python -m pytest -q` from `backend`; for the production frontend check, run `npm run build` from `frontend`.
