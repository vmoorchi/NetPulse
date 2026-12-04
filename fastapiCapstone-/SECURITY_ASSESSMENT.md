# Security Assessment

Assessment date: 2026-12-04

## Scope and Classification

Reviewed the active FastAPI application in `app/`, its routes, services, repositories, SQLAlchemy database models, Pydantic models, logging setup, dependency/configuration files, React client source, and backend tests. The repository README identifies this as a training application, not a production deployment template. Classifications describe observed code, not a deployment penetration test.

| Area | Classification | Evidence and limits |
| --- | --- | --- |
| Authentication | Already protected | `POST /auth/login` verifies Argon2 password hashes and returns a signed HS256 token with required `sub`, `iat`, and `exp` claims and a 30-minute lifetime. Protected requests re-read the user from SQLite and reject missing, invalid, expired, inactive, or deleted accounts with generic 401 responses and `WWW-Authenticate: Bearer`. Account provisioning and login rate limiting remain operational follow-ups. |
| Authorization | Already protected | Device, alert, analytics, and probe routes require an active user. All authenticated roles may read; only the current database `admin` role can register devices or update status. Role changes are effective for existing tokens because authorization uses the current row. |
| Validation | Already protected | FastAPI/Pydantic validates request bodies and typed query parameters. Device IDs, path IDs, search terms, usernames, and passwords have bounds; device types/statuses are literals, IP addresses use `IPv4Address`, names must be nonblank, and pagination has limits. Validation responses omit submitted input values so passwords are not echoed. |
| SQL queries | Already protected | The active SQLAlchemy repository builds queries with ORM expressions and bound values. No dynamically interpolated SQL was found in the application repository. |
| XSS | Already protected | The React client renders API-derived text through normal JSX interpolation. No `dangerouslySetInnerHTML`, `innerHTML`, or equivalent raw-HTML sink was found in `frontend/src/`. |
| Error handling | Already protected | Invalid credentials/tokens return generic 401 responses, insufficient roles return 403, validation responses omit submitted input, and known device errors preserve their 404/409 contracts. Unexpected errors are logged without exception messages/source lines/locals and re-raised. Verify production ASGI-server error behavior before deployment. |
| Secrets | Requires review | Passwords use Argon2 hashes and unknown or malformed hashes trigger dummy verification. `JWT_SECRET_KEY` is loaded from `.env`/environment or generated randomly at process start; no hardcoded fallback exists. The generated key is ephemeral, so deployments must securely configure and rotate a stable secret. Keep `.env` private and replace the example placeholder. |
| Logging | Already protected | Structured request IDs, hashed device identifiers, top-level sensitive-field redaction, and exception traces without messages/source lines/locals are implemented. The README documents limitations, including separate Uvicorn access logs and unmatched request paths. |
| CORS | Already protected | CORS is restricted to the configured frontend origins (Vite localhost origins by default), `GET`/`POST`/`PATCH`, and `Authorization`, `Content-Type`, and `X-Request-ID`; credentials are disabled. CORS is not authentication and does not restrict non-browser clients. |
| Security headers | Already protected | Responses set `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: strict-origin-when-cross-origin`; tests also cover CORS preflight responses. |

The app also sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: strict-origin-when-cross-origin`. The simulated probe only reads the requested device and returns a fixed simulated result; it does not modify device or alert records.

## User Model Boundary

The `users` table is created through the existing `Base.metadata.create_all()` startup path; existing SQLite files and device/alert records are not replaced. `UserResponse` intentionally has no password-hash field. Startup does not seed users and there is no public account-provisioning route. The optional `scripts.seed_users` command reads two minimum-12-character passwords from ignored `.env`, inserts only missing `admin`/`viewer` accounts, and skips existing rows without overwriting them. Tests prove two-run idempotency and preservation of existing device and alert rows.

## Route Matrix

| Route | Access |
| --- | --- |
| `GET /health`, `GET /docs`, `GET /redoc`, `GET /openapi.json` | Public |
| `POST /auth/login` | Public; valid credentials required for a token |
| `GET /auth/me` | Active authenticated user |
| `GET /devices`, `/devices/{id}`, `/devices/summary`, `/devices/{id}/probe` | Active authenticated user |
| `GET /alerts`, `GET /analytics/devices` | Active authenticated user |
| `POST /devices`, `PATCH /devices/{id}/status` | Active admin only |

## Baseline Verification

- Backend before changes: `75 passed`, with one Starlette deprecation warning about using `httpx` with `starlette.testclient`.
- Frontend before changes: `npm run build` succeeded (`tsc -b` and Vite production build).
- The workspace's stated reference of 54 backend tests did not match the observed baseline of 75.
- Final backend suite: `91 passed`, with one existing Starlette/httpx deprecation warning.
- Frontend: `npm run build` succeeded (TypeScript and Vite production build).
- Environment: `pip check` reported no broken requirements.
- Live checks on `127.0.0.1:8001`: health returned 200; unauthenticated `/auth/me` returned 401 with a Bearer challenge; all three security headers and the allowed Vite CORS origin were present.
- Final live SQLite counts: 18 devices, 5 alerts, and 2 users. The first live seed inserted two users; the second skipped both. Device and alert counts remained unchanged.
- Isolated seeder integration tests retain first-run hashes/roles, preserve existing device/alert rows, verify both profiles, and check viewer/admin writes.
- Live HTTP login checks for admin and viewer returned 200; both `/auth/me` profiles had the expected role and no password-hash field. Missing-token access returned 401 with a Bearer challenge.
- Browser automation verified real admin sign-in, session restoration after refresh, and sign-out. Mock-fixture checks verified viewer UI write controls are hidden and responsive login/dashboard layouts. Desktop and mobile screenshots were captured without passwords, hashes, tokens, or signing secrets visible.
- The real `.env` is ignored by Git; its values were not read into output or recorded in this assessment.

## Pending Production Checks

- Transport is local HTTP; production deployment must use HTTPS.
- No MFA, refresh tokens, immediate token revocation, password-reset flow, or production login rate limiting is provided.
- Verify operational secret storage/rotation, database backup/recovery, and production ASGI error/access-log behavior before deployment.
- Browser account checks require locally configured demo passwords. Screenshots must not include passwords, password hashes, tokens, or signing secrets.