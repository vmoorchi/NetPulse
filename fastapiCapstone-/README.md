# NetPulse Device API

NetPulse is a training FastAPI application for registering network devices, tracking their status, and generating offline alerts. It demonstrates layered design, async programming, SQLite persistence, transaction handling, testing, and structured logging.

## Setup and run

Run these commands from this directory (`fastapiCapstone-`), using a Python version that supports the project's type syntax (Python 3.10 or later):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

On macOS or Linux, activate the environment with `source .venv/bin/activate` instead. The dependencies include FastAPI 0.121 or newer, SQLAlchemy 2.x, Uvicorn, Pydantic, pytest, httpx (for FastAPI's TestClient), and structlog.

Open [Swagger UI](http://127.0.0.1:8000/docs) to try the endpoints, or view the [OpenAPI document](http://127.0.0.1:8000/openapi.json). `--reload` is intended for development.

## API walkthrough

In Swagger UI, use **Try it out** and **Execute** for each request:

1. `POST /devices` with the following body creates a device and returns `201`:

   ```json
   {
     "device_id": "router-01",
     "name": "Main router",
     "device_type": "router",
     "ip_address": "192.168.1.10",
     "status": "online"
   }
   ```

2. Use `GET /devices` to list devices and `GET /devices/router-01` to read one. `GET /devices/summary` reports the total, online and offline counts, and sorted unique device types.
3. Use `PATCH /devices/router-01/status` with `{"status": "offline"}` to update the device. `GET /alerts` then shows the offline alert.
4. `GET /devices/router-01/probe` runs a **simulated** async probe; it does not change the device or alerts. `GET /health` returns `{"status": "ok"}`.
5. `GET /analytics/devices` returns read-only device and alert analytics. It includes totals, counts by device type and status, alert counts for each registered device (including zero-alert devices), devices with repeated alerts, and the ten newest alerts. Its JSON response has this shape:

   ```json
   {
     "total_devices": 1,
     "online_devices": 1,
     "offline_devices": 0,
     "counts_by_device_type": [
       {"device_type": "router", "count": 1},
       {"device_type": "switch", "count": 0},
       {"device_type": "server", "count": 0}
     ],
     "counts_by_status": [
       {"status": "online", "count": 1},
       {"status": "offline", "count": 0}
     ],
     "total_alerts": 1,
     "alert_counts_per_device": [
       {"device_id": "router-01", "name": "Main router", "alert_count": 1}
     ],
     "repeated_alert_devices": [],
     "latest_alerts": [
       {
         "alert_id": 1,
         "device_id": "router-01",
         "message": "Device router-01 went offline.",
         "timestamp": "2026-12-01T07:18:31Z"
       }
     ]
   }
   ```

Registration requires `device_id`, a nonblank `name`, `device_type`, and `ip_address`. The `device_type` must be `router`, `switch`, or `server`; `ip_address` must be IPv4; and `status` is optional, defaulting to `online` (the only other allowed value is `offline`). Duplicate IDs return `409`, missing devices return `404`, and invalid input returns `422` with field-level validation details.

`GET /devices` returns a JSON list sorted by `device_id`. Optional `status` and `device_type` filters combine with a case-insensitive `search` substring over the ID, name, and IP address. `limit` must be 1–100 and `offset` must be nonnegative. Without either pagination parameter all matches are returned; with only `offset`, the default page size is 50.

To insert 15 sample devices into the same SQLite database used by the app, run from this directory:

```powershell
python -m scripts.seed_devices
```

The script uses stable `netpulse-demo-*` device IDs, skips IDs that already exist without modifying them, and reports inserted and skipped counts. Its sample IP addresses are documentation-only addresses, not real probe targets. Run it from the same working directory as the server so both use the same database.

An alert is created only on an **online-to-offline transition**. Registering an already-offline device or repeating an offline update does not create an alert. Returning online and going offline again creates a new alert.

There is no public DELETE endpoint. To demonstrate all four CRUD operations without changing the app database, run:

```powershell
python -m examples.sqlite_crud_demo
```

The demo creates its own temporary SQLite database and deletes only its sample device. To compare sequential and concurrent simulated probes, run `python -m examples.async_probe_demo`.

## Persistence and architecture

The HTTP routes call `DeviceService`, which uses the `DeviceRepository` protocol. The active `SQLAlchemyDeviceRepository` stores devices and alerts in SQLite; the in-memory implementation is retained for tests and comparison. Pydantic models define the API contracts, while ORM rows remain in the database layer.

On startup, SQLAlchemy creates missing tables using `Base.metadata.create_all`. It also creates the alert lookup indexes `ix_alerts_device_id` and `ix_alerts_timestamp_id` if they are missing. The SQLite URL is `sqlite:///./netpulse.db`, so the database location depends on the **working directory** used to launch Uvicorn. Restarting from the same directory preserves devices and alerts. This beginner lab has no migration framework; `create_all` does not migrate existing tables.

Each request uses a function-scoped session. The session dependency commits once on successful completion, rolls back on an exception, and closes the session. A status change and its offline alert are staged in the same transaction, so a failed transaction persists neither. Repository methods do not commit.

`netpulse.db` and its SQLite sidecar files are ignored by Git. Do not include them in a submission. `__pycache__` is also ignored for new files, although some historical bytecode files are already tracked in this repository.

## Structured logging and request IDs

Application logging defaults to INFO and uses named `netpulse` loggers integrated with standard Python logging. Structlog emits JSON events with `event`, `level`, `timestamp`, and, for HTTP requests, `request_id`. A valid registration request emits `device_registration_requested`, including on a duplicate; after the insert is staged it emits `device_registered`. Actual status transitions emit `device_status_changed` with previous and new statuses, and an online-to-offline transition also emits `offline_alert_created` when the alert is staged. These events occur **before transaction commit**, so they do not prove the writes were persisted. A duplicate or missing device emits one `device_error` WARNING with the error type. Device events use a SHA-256 fingerprint for `device_id`, not the raw ID.

Each request emits one `request_completed` event with its method, route template (or path if unmatched), status code, and elapsed milliseconds measured through response creation, not response streaming. Query strings and bodies are excluded; unmatched paths are logged as supplied, so clients should not put secrets in paths. Unexpected exceptions emit a `request_failed` ERROR with the exception type and stack locations, omitting exception messages, source lines and local variables; the exception is re-raised and the completion event records status 500.

Clients may supply one `X-Request-ID` containing 1–64 ASCII letters, digits, underscores, or hyphens. Missing, invalid, or repeated values are replaced with a generated UUID. The chosen value is bound to the request's logging context and returned in the response header. Context is cleared after the request.

For example, the following application events illustrate a successful status update (timestamps and duration are illustrative):

```json
{"event":"device_status_changed","level":"info","timestamp":"2026-12-01T07:18:31Z","request_id":"lab-trace-401","device_id":"ea335d8c533a143f18910ace1827deb9474c69696bbb457f5aae1a6793e617ce","previous_status":"online","status":"offline"}
{"event":"offline_alert_created","level":"info","timestamp":"2026-12-01T07:18:31Z","request_id":"lab-trace-401","device_id":"ea335d8c533a143f18910ace1827deb9474c69696bbb457f5aae1a6793e617ce"}
{"event":"request_completed","level":"info","timestamp":"2026-12-01T07:18:31Z","request_id":"lab-trace-401","method":"PATCH","path":"/devices/{device_id}/status","status_code":200,"duration_ms":26.2}
```

`request_id` correlates events from a request, while the `device_id` fingerprint identifies the device across requests. Clients should use a different request ID for each request: reusing one makes events from separate requests indistinguishable by ID alone. INFO records normal workflow and request completion, WARNING records handled duplicate or missing-device errors, and ERROR records unexpected failures.

As a last-resort safety net, the JSON logging pipeline masks values of top-level fields named `password`, `token`, `api_key`, `authorization`, or `secret`, matched case-insensitively. It does not inspect nested structures or redact values embedded in messages or other field names. Developers must still avoid logging whole request bodies, personal data, and nested sensitive structures. Uvicorn's separate access logs are not covered by this processor and may include request URLs; avoid putting secrets in URLs and configure server logging appropriately.

## ASGI and WSGI

Uvicorn is the ASGI server and FastAPI provides the ASGI application. ASGI supports asynchronous endpoints, such as the simulated probe, unlike the older synchronous WSGI interface. In this small lab, the async probe currently performs a synchronous SQLAlchemy lookup on the event loop, which can block it; for production, move that lookup to a sync route or worker thread, or use an async database driver.

## Tests

From this directory, run:

```powershell
python -m pytest -q
```

The suite covers API responses, summary and alert rules, repository behavior, persistence across sessions, rollback atomicity, structured logging, and request-ID validation and isolation, including TestClient requests. SQLite tests use temporary databases rather than the normal `netpulse.db`. The original in-memory service and `asyncio.run` probe tests remain part of the suite.

## Submission evidence

Submission evidence is kept locally in the repository's ignored `submissions/` directory, rather than committed to the repository. Do not include database files, credentials, or personal data in submissions.
