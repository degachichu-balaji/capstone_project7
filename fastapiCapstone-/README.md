# Device API

A small modular FastAPI service for registering and managing network devices. Routes handle HTTP requests, the service layer applies device rules, the SQLAlchemy repository stores devices in SQLite, and the events module creates alerts when a device goes offline.

Device and alert data is stored in the project's SQLite database (`netpulse.db`) and persists across application restarts.

The database also defines a `users` table with unique usernames, password hashes, `admin` or `viewer` roles, active status, and UTC creation timestamps. Application startup creates the table if it does not exist using `Base.metadata.create_all()`; existing device and alert data is preserved. This creates missing tables but does not migrate existing table schemas.

User request and response schemas are defined in `app/schemas.py`; user responses do not include password hashes. Login and role checks are implemented. Demo users are created only when the explicit seed command is run.

## Setup

From the project root, create and activate a virtual environment, then install the dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Set a strong random `JWT_SECRET_KEY` in the environment or in an ignored project-root `.env` file. For a new local `.env`, generate a key without displaying it:

```bash
python -c 'import os, secrets; fd = os.open(".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, ("JWT_SECRET_KEY=" + secrets.token_urlsafe(48) + "\n").encode()); os.close(fd)'
```

This command intentionally refuses to overwrite an existing file. If `.env` already exists, add a strong random key securely instead. `.env.example` documents the variables but contains only a placeholder; do not use that placeholder as a key. The server refuses to start without a sufficiently long configured key. Protect the key, use HTTPS outside local development, and note that rotating it invalidates existing tokens.

`CORS_ORIGINS` is a comma-separated list of explicit frontend origins. It defaults to `http://localhost:5173,http://127.0.0.1:5173`; configure the actual deployment origins rather than a wildcard.

## Demo Users

Privately add `DEMO_ADMIN_PASSWORD` and `DEMO_VIEWER_PASSWORD` to the existing ignored project `.env` file. Set each to a non-placeholder password of at least 12 characters; do not share passwords in chat or commit the file. The example file contains placeholders only.

From the project directory, run `python -m scripts.seed_users`. It creates active `admin` and `viewer` users with their corresponding roles and Argon2 hashes. Running it again skips existing usernames without changing their passwords, roles, or active status. An empty database reports two inserted users on the first run and two skipped users on the second. Existing device and alert records are not modified. If an existing username was previously changed or disabled, the script deliberately does not repair it.

## Run

Start the development server from the project root:

```bash
uvicorn app.main:app --reload --port 8001
```

Open [http://127.0.0.1:8001/docs](http://127.0.0.1:8001/docs) for the interactive Swagger UI. The generated OpenAPI document is at [http://127.0.0.1:8001/openapi.json](http://127.0.0.1:8001/openapi.json).

Run the standalone asynchronous probe timing demo from the project root (no database or API server required):

```bash
python -m examples.async_probe_demo
```

## Authentication and Endpoints

`POST /auth/login` accepts a JSON object with `username` and `password`, and returns a bearer token valid for 30 minutes. Send it as `Authorization: Bearer <token>` on protected requests. Active users and their current roles are checked in the database on each request. Failed authentication returns a generic `401` with `WWW-Authenticate: Bearer`; insufficient permissions return `403`.

| Access | Routes |
| --- | --- |
| Public | `POST /auth/login`, `GET /health`, `/docs`, `/redoc`, `/openapi.json` |
| Active viewer or admin | `GET /auth/me`, `GET /devices`, `GET /devices/summary`, `GET /devices/{device_id}`, `GET /devices/{device_id}/probe`, `GET /alerts`, `GET /analytics/devices` |
| Active admin only | `POST /devices`, `PATCH /devices/{device_id}/status` |

The probe is simulated and does not contact devices or change records. API validation limits device IDs to 1-64 characters and names to 1-128 characters after trimming whitespace. Validation errors do not echo submitted values.

Device endpoints:

- `POST /devices` registers a device and returns `201`.
- `GET /devices` lists devices and optionally accepts `status`, `device_type`, `search` (case-insensitive match against device ID, name, or IP), `limit` (1-100), and `offset` (0 or greater). Results are sorted by device ID before pagination. Without pagination parameters, all matching devices are returned; an offset without a limit uses the default page size of 20.
- `GET /devices/summary` returns device totals, status counts, and sorted unique device types.
- `GET /analytics/devices` returns read-only aggregate device/type/status counts, alert totals per device, devices with repeated alerts, and each device's latest alert.
- `GET /devices/{device_id}` retrieves a device.
- `PATCH /devices/{device_id}/status` updates a device to `online` or `offline`.
- `GET /alerts` lists offline alerts. An alert is created when an existing device changes from `online` to `offline`.
- `GET /health` returns `{"status":"ok"}`.

Device types are `router`, `switch`, or `server`; IP addresses must be IPv4. Status defaults to `online` when omitted during registration.

Seed the 15 demo devices from the project root with `python -m scripts.seed_devices`. Existing records with a matching demo name or IP address are skipped; new rows receive UUID device IDs.

For the Hands-on 7 alert analytics demonstration, back up `netpulse.db` before running `python -m scripts.demo_alerts seed`. The seed adds only three alerts marked `[DEMO:NETPULSE-ALERTS:v1]`, skips them on repeat runs, and requires the existing `RTR-201` and `RTR-203` devices. Remove only those marked rows with `python -m scripts.demo_alerts cleanup`.

## Tests

Run the service tests from the project root:

```bash
python -m pytest -q
```

## Dashboard

With the FastAPI server running at `http://127.0.0.1:8001`, start the dashboard in another terminal:

```bash
cd frontend
npm install
npm run build
npm run dev
```

Open the Vite URL shown in the terminal (usually `http://localhost:5173`). The Vite development server proxies `/auth`, `/devices`, `/alerts`, and `/analytics` to the FastAPI service on port 8001. Sign in with an existing active user. The dashboard fetches protected data only after login and keeps the token and profile in memory, so a refresh or logout requires signing in again. Admins can register devices and change their status; viewers can read the dashboard but cannot access those controls. The backend enforces permissions independently. A `401` clears the session, while a `403` displays a permission error.

This local setup uses HTTP and is not production-ready. It has no MFA, refresh tokens, individual token revocation, password reset, or production login rate limiting. Disabling or deleting a user takes effect on the next authenticated request.

## Structured Logging and Redaction

Application events are emitted as JSON. The logging processor masks values whose exact field names are `password`, `hashed_password`, `token`, `access_token`, `refresh_token`, `api_key`, `authorization`, or `secret`, matched without regard to case. This redaction is a last-resort safety net, not permission to log sensitive data. Developers must still avoid logging complete request bodies, personal data, or nested structures that may contain sensitive values.
