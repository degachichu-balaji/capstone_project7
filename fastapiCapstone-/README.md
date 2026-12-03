# Device API

A small modular FastAPI service for registering and managing network devices. Routes handle HTTP requests, the service layer applies device rules, the SQLAlchemy repository stores devices in SQLite, and the events module creates alerts when a device goes offline.

Device and alert data is stored in the project's SQLite database (`netpulse.db`) and persists across application restarts.

## Setup

From the project root, create and activate a virtual environment, then install the dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run

Start the development server from the project root:

```bash
uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) for the interactive Swagger UI. The generated OpenAPI document is at [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json).

Run the standalone asynchronous probe timing demo from the project root (no database or API server required):

```bash
python -m examples.async_probe_demo
```

## Endpoints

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

With the FastAPI server running at `http://127.0.0.1:8000`, start the dashboard in another terminal:

```bash
cd frontend
npm install
npm run build
npm run dev
```

Open the Vite URL shown in the terminal (usually `http://localhost:5173`). The Vite development server proxies `/devices` to the FastAPI service.

## Structured Logging and Redaction

Application events are emitted as JSON. The logging processor masks values whose exact field names are `password`, `token`, `api_key`, `authorization`, or `secret`, matched without regard to case. This redaction is a last-resort safety net, not permission to log sensitive data. Developers must still avoid logging complete request bodies, personal data, or nested structures that may contain sensitive values.
