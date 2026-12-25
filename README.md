# Coverly Insurance Management Platform

Coverly is a role-aware insurance management platform built with Flask, SQLAlchemy, PostgreSQL, React, TypeScript, Tailwind CSS, and Chart.js. It supports the customer, Agent, and Administrator workflows from onboarding through claims adjudication and operational reporting.

## Architecture

- **API:** Flask app factory, JWT access/refresh tokens, Marshmallow validation, SQLAlchemy models, and Alembic migrations under `backend/`.
- **Frontend:** React + TypeScript + Vite SPA under `frontend/`. The API client attaches bearer access tokens and retries one eligible 401 after refreshing the access token.
- **Database:** PostgreSQL. SQLite in-memory databases are used by the backend tests.
- **Documents:** Validated uploads are stored outside the static web root. Docker Compose mounts a persistent `uploaded_documents` volume.
- **Payments:** Payment outcomes are simulated for the internship demo. No real payment gateway is connected.
- **Authorization:** Admins have platform-wide visibility; Agents are portfolio-scoped, with only minimal customer contact details and linked claim evidence shown for reassigned claims; Customers see their own records.

## Local development

### Backend

1. Copy `.env.example` to `.env`; set a local PostgreSQL connection and unique `SECRET_KEY` and `JWT_SECRET_KEY` values.
2. From `backend`, create and activate the isolated environment and install requirements:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

3. Apply migrations and run Flask:

   ```powershell
   flask --app app:create_app db upgrade
   flask --app app:create_app run
   ```

The API listens on `http://localhost:5000`; check `GET /api/v1/health`.

### Environment variables

`.env.example` contains safe placeholders; replace its secrets and database password for local use. The application requires `SECRET_KEY` and `JWT_SECRET_KEY` outside tests. Configure `DATABASE_URL` for the local PostgreSQL instance; Docker Compose uses `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD` to configure its database and backend connection.

Optional settings are `FLASK_CONFIG` (defaults to `development`), `UPLOAD_DIR` (document storage directory), `CORS_ALLOWED_ORIGINS` (comma-separated browser origins), `GUNICORN_WORKERS` (Compose default: `3`), and `VITE_API_BASE_URL` (public API origin; blank uses the same origin). For a non-default local Flask address, set frontend-only `VITE_DEV_API_TARGET` before starting Vite. Demo seeding optionally accepts `SEED_ADMIN_PASSWORD`, `SEED_AGENT_A_PASSWORD`, `SEED_AGENT_B_PASSWORD`, `SEED_CUSTOMER_A_PASSWORD`, and `SEED_CUSTOMER_B_PASSWORD`; unset values are generated and printed once for newly created demo accounts.

### Frontend

From `frontend`, install packages and run the Vite development server:

```powershell
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` requests to `http://127.0.0.1:5000` by default. Override the development target with `VITE_DEV_API_TARGET` if Flask listens elsewhere. Set `VITE_API_BASE_URL` only when the API is served from a different public origin.

Verify the frontend with:

```powershell
npm run typecheck
npm run build
```

## Docker Compose

Install Docker Desktop, copy `.env.example` to `.env`, replace all example passwords and secrets with local values, then run from the repository root:

```powershell
docker compose config
docker compose up --build
```

Open the frontend at `http://localhost:8080`; Nginx serves the SPA with history fallback and reverse-proxies `/api/` to Gunicorn. The backend waits for PostgreSQL health, runs `flask db upgrade`, then starts Gunicorn as a non-root user. PostgreSQL and uploaded documents use named persistent volumes. The Compose backend runs with `FLASK_CONFIG=production`; the demo seed script intentionally refuses production mode.

Stop the stack with `docker compose down`. To remove the local database and uploaded demo files as well, use `docker compose down -v` only when you intend to delete that development data.

## Demo walkthrough

1. In a development environment, set `FLASK_CONFIG=development` and run `python seed.py` from `backend` to create the demo portfolio. Set `SEED_ADMIN_PASSWORD`, `SEED_AGENT_A_PASSWORD`, `SEED_AGENT_B_PASSWORD`, `SEED_CUSTOMER_A_PASSWORD`, and `SEED_CUSTOMER_B_PASSWORD` before the first run to choose local demo credentials; otherwise the script prints generated temporary passwords once. Repeated runs preserve existing account passwords and do not duplicate seeded records.
2. Sign in as an Admin to manage products, team accounts, customer assignment, audit activity, and platform reports.
3. Sign in as an Agent to onboard customers, review KYC, issue policies for verified customers, and work portfolio or reassigned claims within the backend-provided scope.
4. Sign in as a Customer to view policies, run a clearly labeled mock payment, retrieve a successful receipt, submit a covered incident, and attach claim evidence.

## API overview

All API routes are under `/api/v1`.

| Area | Routes |
| --- | --- |
| Session | `POST /auth/register`, `/auth/login`, `/auth/activate`, `/auth/refresh`; `GET /auth/me` |
| Staff | `GET/POST /users`; `PATCH /users/<id>/status` (Admin only) |
| Customers | `GET/POST /customers`, `GET/PATCH /customers/<id>`, `POST /customers/<id>/activation-code`, `GET /customers/me` |
| Products | `GET/POST /products`, `GET/PATCH /products/<id>`, `GET /products/<id>/versions` (writes Admin-only) |
| Policies & payments | `GET/POST /policies`, policy cancel/renew routes, `GET /policies/<id>/certificate.pdf`, `POST/GET /policies/<id>/endorsements` (Admin writes; reads follow policy scope), mock payment execute/list and successful JSON/PDF receipt routes |
| Claims & documents | `GET/POST /claims`, claim reassign/adjudicate routes, document upload/list/verify/download routes |
| Notifications | `GET /notifications` (paginated with unread count), `PATCH /notifications/<id>/read`, `POST /notifications/read-all` |
| Audit & reports | `GET /audit-logs` (Admin-only); `GET /reports/dashboard` (Admin or Agent portfolio scope); `GET /reports/exports/payments.csv` and `/reports/exports/claims.csv` (Admin global, Agent scoped; 30-day default window) |

Paginated list APIs return `{ data, meta }` envelopes. Dashboard monthly collections use PAID payment dates (cash received), in INR, and the UI charts distinguish approved, partially approved, rejected, and open claims.

Commercial product-term edits create immutable versions. Policy responses include `product_version_id` and `product_version_number`; issuance and renewal pin the current version. Product-version history is visible to Admins, Agents, and Customers for active products, and Admins only for inactive products.

The React workspace includes product version history, scoped policy endorsement history with Admin-only amendments, authenticated on-demand PDF certificate and receipt downloads, and a notification center with unread counts and 60-second polling. Admins and Agents can download bounded-range payment and claims CSV exports from the dashboard; export columns are sanitized for spreadsheet formula injection.

## Verification

Run backend checks from `backend`:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m compileall -q app migrations seed.py wsgi.py
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m flask --app app:create_app db check
```

`db check` requires a reachable database with the current migrations applied. To exercise every migration revision against temporary in-memory SQLite instead, run from `backend`:

```powershell
$env:FLASK_CONFIG = "testing"
.\.venv\Scripts\python.exe -m flask --app app:create_app db upgrade
Remove-Item Env:\FLASK_CONFIG
```

This does not alter a persistent database. PostgreSQL-specific behavior and a Docker Compose deployment require those services to be available.

Run frontend checks from `frontend`:

```powershell
npm run lint
npm run typecheck
npm run build
```
