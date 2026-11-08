# Phase 20.1 — Project Audit Report

**Audit date:** 2026-11-08  
**Scope:** Static review of application code/configuration, existing audit and
Phase 19 reports, automated tests, and offline Alembic metadata. No production
database, live Gemini/Gmail/job-board provider, or deployment was accessed.

## 1. Executive summary

The project has a connected React/Vite frontend and FastAPI backend for
authentication, resumes, saved jobs/discovery, recommendations, application
tracking, interviews, reminders, activity, analytics, the career agent, cover
letters, and Gmail draft creation. The backend test suite exercises the
database/API workflows locally; frontend tests cover selected page workflows.
External provider success is not established by those mocks.

One confirmed configuration defect was fixed: FastAPI ignored the existing
`CORS_ORIGINS` setting and instead used a hard-coded local-origin allowlist.
The middleware now uses `settings.cors_origins`; the existing CORS preflight
test passes.

No confirmed critical or high-severity exploit was found in the reviewed paths.
Open risks include browser-readable JWT storage, missing login throttling,
request-body limits applied after multipart parsing, and a legacy migration
that may fail when applied to a populated database containing unowned jobs.
These need broader security/deployment or data-migration decisions and were not
changed in this phase.

The recurring cover-letter 504 is consistent with provider HTTP 504 responses.
The application still performs at most two attempts, distinguishes provider
504s from local HTTP-client timeouts in its new logs, and does not increase
retry count or timeout. No live Gemini calls were made.

## 2. Project architecture findings

- **Frontend:** React, Vite, Tailwind, React Router, Axios; page/service modules
  call the versioned API.
- **Backend:** FastAPI routers, Pydantic request/response schemas, service
  modules, SQLAlchemy models, and Alembic migrations.
- **Persistence:** PostgreSQL-compatible migrations; automated backend fixtures
  use in-memory SQLite, not a live PostgreSQL or Neon database.
- **External integrations:** Google GenAI for AI workflows, job-board discovery
  providers, and Google OAuth/Gmail for draft creation. Live credentials and
  provider calls were not exercised.
- **Documentation reviewed:** `README.md`, `PROJECT_AUDIT_REPORT.md`,
  `PHASE_19_AUDIT_REPORT.md`, Phase 19.2–19.9 reports, and prior Gemini
  investigation/fix reports.

The Phase 15 `PROJECT_AUDIT_REPORT.md` is historical and contains statements
superseded by later implementation reports (for example, frontend tests and
the current migration head). Prefer the later Phase 19.9 QA report and this
report for current status.

## 3. Backend audit findings

### Fixed — CORS configuration not applied (Medium)

- **Observed:** `backend/app/core/config.py` defines `cors_origins`, and
  `.env.example` documents a JSON-array setting, but `backend/app/main.py`
  configured CORS with hard-coded localhost origins.
- **Impact:** A configured deployed frontend origin could fail browser
  preflight even when listed in `CORS_ORIGINS`.
- **Fix:** CORS middleware now reads `settings.cors_origins`.
- **Verification:** The existing
  `tests/test_api.py::test_cors_allows_vite_frontend` and new
  `tests/test_cors_configuration.py::test_cors_allows_configured_origin` pass.

### Unresolved findings

| Severity | Finding and evidence | Recommendation |
|---|---|---|
| **Medium** | Login has no evident per-account/source throttling in `app/api/v1/endpoints/auth.py` and `app/services/auth.py`. Repeated guesses can invoke password verification repeatedly. | Add shared rate limiting and monitoring, with deployment-aware storage and carefully chosen limits. |
| **Medium** | Resume byte limit is enforced while the handler reads `UploadFile` in `app/api/v1/endpoints/resumes.py`; multipart parsing/spooling occurs before that handler check. | Enforce request-body limits at the reverse proxy/server or parser, retaining the existing service-level validation. |
| **Medium (conditional)** | Automation run history is in-process memory in `app/automation/automation_service.py`; it is not durable across restarts or shared across multiple workers. | Use shared/persistent storage if history must survive restarts or be consistent across workers. |
| **Low/Medium** | Several feature APIs are exercised with SQLite-backed tests rather than PostgreSQL. Passing tests do not establish PostgreSQL-specific migration, timestamp, or locking behavior. | Add disposable PostgreSQL-compatible migration and timestamp round-trip CI coverage. |

No cross-user resource ownership or Gmail OAuth state/token-encryption defect
was confirmed in the inspected paths. Existing user-scoped API tests cover
ownership behavior for core resources and Phase 19 workflows.

## 4. Frontend audit findings

### Unresolved findings

| Severity | Finding and evidence | Recommendation |
|---|---|---|
| **Medium** | `frontend/src/context/AuthContext.jsx` stores the access token in `localStorage`; `frontend/src/lib/api.js` reads it into the Authorization header. Any successful same-origin script injection could access it. | Consider an `HttpOnly`, `Secure`, `SameSite` cookie design; otherwise retain strong XSS defenses and short token lifetimes. |
| **Medium (conditional)** | `frontend/src/lib/api.js` falls back to `http://localhost:8000/api/v1` when `VITE_API_BASE_URL` is unset. A misconfigured deployment build would target the end user's localhost. | Require deployment configuration or use a same-origin API proxy. |
| **Low** | The Topbar “Search anything…” input has no state, submit action, or navigation behavior. | Implement search in a future feature phase or remove/disable the inert control. |
| **Low** | `StrictMode` effect replay can duplicate `/auth/me` restoration because the restoration request is not aborted/deduplicated. | Abort or coordinate the restoration request if duplicate development calls cause problems. |
| **Low** | The router has no product-specific catch-all route for unknown paths. | Add a not-found page with a safe navigation path. |

Frontend automated tests cover dashboard, reminders, analytics, application
timeline, notifications, and cover-letter retry behavior. Dedicated page tests
were not found for authentication, resume, jobs/discovery, recommendations,
interviews, or the AI agent. This is a coverage gap, not evidence that those
flows are broken.

No browser-based authenticated end-to-end pass or visual viewport inspection
was performed in this phase.

## 5. Database and migration findings

- Alembic reports one head: **`d2a14f7b8c30`**, matching the head reported for
  Phase 19.9 and provided in the project status.
- The revision files form one linear chain; offline `alembic upgrade head
  --sql` generation passed.
- **No database connection was made.** `alembic current`, schema introspection,
  production migration status, and Neon access were intentionally not run.
- **Medium, conditional migration risk:** `a388717434a3` adds non-null
  `jobs.user_id` and its foreign key without a data backfill. Applying that
  historical migration to a populated database containing legacy jobs may
  fail. The user reports that the current database migration was successfully
  applied; this audit does not independently verify that report or establish
  safety for other populated installations. Do not rewrite an already-applied
  migration; any remediation should use a reviewed forward migration or a
  documented precondition.
- PostgreSQL timezone round trips and the full migration chain against a
  disposable PostgreSQL database remain unverified. SQLite tests do not prove
  those behaviors.

## 6. Security findings

- No critical/high issue was confirmed in the inspected ownership,
  authorization, OAuth-state, PKCE, or encrypted Gmail refresh-token flows.
- **Medium:** JWT persistence in JavaScript-readable `localStorage` increases
  exposure if an XSS is introduced.
- **Medium:** No visible login throttling was found.
- **Medium:** Multipart payload size is not constrained before parser spooling.
- CORS is now driven by the configured explicit origin list; no wildcard-origin
  change was introduced.
- No secret values, resume contents, provider prompts, or credentials were
  inspected or included in this report.

## 7. Feature integration status

“Mock-tested” means local tests cover the code path with a local database and/or
mocked provider. It does not mean the external service was live-verified.

| Workflow | Status | Verification / dependency |
|---|---|---|
| Signup, login, logout/session restore | Implemented | Backend auth tests exercise registration, login, JWT validation and ownership. No live browser session test; token uses localStorage. |
| Resume upload/version/analysis/history | Implemented | Local upload/storage and resume API tests; Gemini is mocked for analysis. No live Gemini call. |
| Job discovery/filter/save | Implemented | Saved-job and discovery API tests use mocks. Live job-board connectivity/configuration not verified. |
| Resume matching/recommendations | Implemented | Backend paths are tested with mocked Gemini; live model/quota behavior not verified. |
| Application creation/status/history | Implemented | Local persistence/API tests cover job/application and activity paths. |
| Interviews | Implemented | Local API tests cover lifecycle, ownership, timezone, and rollback paths. |
| Reminders/due feed/activity/analytics/dashboard | Implemented | Local API tests and focused frontend tests cover primary data, loading, error, and action flows. No background delivery mechanism was assumed or verified. |
| AI career agent | Implemented | Planner/provider behavior is mocked; no live Gemini verification. |
| Cover letters | Implemented, externally degraded | Mocked generation/retry/error tests pass. Gemini has continued returning provider HTTP 504 in user-reported logs; no live request was made. |
| Gmail OAuth and draft creation | Implemented, externally unverified | OAuth/token/draft tests mock Google; no live OAuth or Gmail API verification. Gmail remains draft-only. |

## 8. Bugs discovered

1. **CORS ignored configured origins — Medium, fixed.** Deployment-specific
   origins could be rejected by browser preflight.
2. **Gemini attempt logs conflated local and provider timeouts — Low, fixed.**
   Provider 504s and `httpx.TimeoutException`s were previously labeled the
   same, and console formatters may omit structured `extra` fields.
3. **Other findings listed in Sections 3–6** are verified source-level risks
   or UX/coverage gaps, not confirmed production incidents.

## 9. Fixes implemented

- `backend/app/main.py`: CORS middleware now consumes `settings.cors_origins`.
- `backend/tests/test_cors_configuration.py`: verifies a configured HTTPS
  origin is allowed through a no-database CORS preflight.
- `backend/app/services/gemini.py`: logs safe attempt number, elapsed time,
  provider HTTP status, retry decision/delay, timeout origin, and final
  classification. Provider HTTP 504 and local HTTP-client timeout now have
  distinct classifications. The existing model, timeout, and two-attempt
  application budget were preserved.
- `backend/tests/test_cover_letters.py`: assertions cover 504 retry behavior,
  permanent-error no-retry behavior, elapsed/log metadata, and provider versus
  local timeout classification.

No new application feature, migration, production deployment, or database
operation was performed.

## 10. Files changed

- `backend/app/main.py`
- `backend/app/services/gemini.py`
- `backend/tests/test_cors_configuration.py`
- `backend/tests/test_cover_letters.py`
- `PHASE_20_1_PROJECT_AUDIT_REPORT.md` (this report)

## 11. Tests and checks

| Check | Result |
|---|---|
| Complete backend pytest suite | **259 passed** |
| Focused cover-letter backend tests | **26 passed** |
| CORS preflight tests (default and configured origins) | **2 passed** |
| Complete frontend test suite | **15 passed across 6 files** |
| Frontend production build | **Passed** |
| Python compile check (`compileall app tests`) | **Passed** |
| `alembic heads` | **One head: `d2a14f7b8c30`** |
| Offline `alembic upgrade head --sql` | **Passed** |
| Frontend lint/type-check | Not configured in package scripts |
| Live browser workflow | Not performed |
| Live Gemini/Gmail/job-board integration | Not performed |
| Production database/current revision | Not accessed |

## 12. Manual verification checklist

1. Configure an allowed deployed frontend origin and verify browser preflight
   and authenticated API requests from that origin.
2. Complete signup/login/logout/session restoration in a browser against a
   non-production backend.
3. Upload/select/analyze a resume and verify version/history behavior.
4. Search/save a job, match/recommend, and move an application through statuses.
5. Schedule and edit an interview; create/complete/snooze a reminder; inspect
   activity and analytics against real test-account records.
6. Exercise Gmail OAuth and create a draft with a dedicated test account; do
   not send the draft.
7. Once Gemini is available, make one controlled cover-letter request and
   compare attempt timing/classification logs with the provider response.
8. Verify the hosting proxy/server timeout exceeds the 65-second frontend
   cover-letter request budget.
9. Validate migrations against a disposable PostgreSQL database containing
   representative legacy data before onboarding an older populated install.

## 13. External provider limitations

- **Gemini:** a provider HTTP 504 remains an external dependency condition
  unless logs show a local client timeout. The configured model remains
  `gemini-3.8-flash`, consistent across AI features. It was not changed and
  provider availability/quota was not tested live.
- **Gmail:** OAuth and draft API calls were mocked in tests; live consent,
  token exchange, and draft creation are unverified.
- **Job boards:** provider behavior is tested with mocks; real source
  availability and deployment configuration are unverified.

## 14. Remaining risks and recommendations

| Severity | Recommendation |
|---|---|
| **Medium** | Add account/source-aware login throttling with shared deployment-safe storage. |
| **Medium** | Enforce an HTTP body-size cap before multipart parsing/spooling. |
| **Medium** | Decide whether JWTs should move to secure HttpOnly cookies; retain XSS defenses either way. |
| **Medium** | Validate the legacy job-ownership migration against representative populated data and document a safe forward remediation if needed. |
| **Medium** | Add disposable PostgreSQL migration, timezone round-trip, and multi-worker persistence checks. |
| **Medium (conditional)** | Require `VITE_API_BASE_URL` in deployed builds or use a same-origin proxy. |
| **Low** | Remove/implement the inert Topbar search, add a not-found route, and deduplicate development session restoration. |
| **Low** | Add frontend lint/static checks if desired; no lint/type-check scripts are currently configured. |
| **Low** | Use shared storage for automation history if it must persist across restarts or workers. |

Phase 20.1 is complete. No Phase 20.2 work was started.
