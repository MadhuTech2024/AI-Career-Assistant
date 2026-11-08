# AI Career Assistant — Phase 15 Project Audit

**Audit date:** 2026-11-08  
**Scope:** Existing frontend, backend, integrations, database models/migrations, tests, configuration, and documentation. This was an audit-only pass: application functionality was not changed. No live Gemini, Gmail, job-board, or production-database requests were made. Secret values and resume contents were not inspected or included.

## Executive summary

The application has a coherent React/Vite + FastAPI architecture with user-owned resume/job/application data, structured API schemas, JWT authentication, Gemini-backed workflows, LangGraph orchestration, Playwright-based public job-board discovery, and a comparatively careful Gmail OAuth/token-encryption implementation. The main resume, saved-job, matching, recommendations, cover-letter, and agent paths are connected to backend endpoints; no incorrect frontend endpoint/method contract was found in the inspected service calls.

It is **not deployment-ready as-is**. The dashboard presents static sample metrics and applications as if they were the signed-in user's data; configured CORS origins are not used; job-board sources are currently unconfigured; resume files are local filesystem data; and there are no frontend automated tests or deployment manifests. The API's in-memory automation history is not durable or shared between workers. Several expected account-management capabilities are absent.

**Verification:** frontend production build passed. Backend suite: **175 passed, 1 failed**. The failing test is sensitive to the local backend `.env`: it intends to test absent Gmail encryption configuration, but the settings loader reads encryption settings from `.env`. The report records the concrete failure and its likely root cause below.

No critical security vulnerability was confirmed from source inspection. The most material security concern is bearer-token storage in `localStorage`, which exposes tokens to any successful same-origin script injection. Login throttling and deployment-level security controls also need attention.

## 1. Current architecture

- **Frontend:** React 19, React Router 7, Vite 8, Tailwind CSS 4, Axios, and Lucide icons. `frontend/src/routes/index.jsx` mounts public login/signup pages and an authenticated layout containing dashboard, resume, jobs, recommendations, cover letters, agent, applications, and profile pages.
- **Backend:** FastAPI exposes versioned routes from `backend/app/api/v1/router.py`. Endpoints delegate to service modules; Pydantic schemas define request/response contracts; SQLAlchemy 2 models use Alembic migrations.
- **Persistence:** users, resumes, jobs, applications, Gmail OAuth states, and Gmail accounts have relational models. Resume binary data is stored separately in a local upload directory. Automation run history and generated AI outputs are not database-persisted.
- **AI:** `backend/app/services/gemini.py` centralizes Google GenAI client setup, structured response validation, and provider error mapping. Resume analysis, job matching, cover letters, recommendations, and the LangGraph request planner call this service.
- **Agent:** `backend/app/agents/graph.py` plans one task using Gemini, executes at most one registered tool, and returns a structured result. The frontend supplies a bounded recent conversation context; there is no server-side conversation store.
- **External integrations:** Gmail OAuth uses one-time state records and PKCE; Gmail refresh tokens are encrypted with AES-GCM. Job discovery is limited to configured Greenhouse and Lever sources and uses Playwright/browser-manager code.
- **Configuration/deployment:** environment-based configuration and example env files exist. The root README describes a Vercel/Render/Neon direction, but no Docker, Render, Vercel, Procfile, or CI workflow manifest was found in the inspected project tree.

## 2. Feature inventory

| # | Module | Existing behavior and audit status | Main gaps / observed limitations |
|---|---|---|---|
| 1 | Authentication and authorization | **Working:** registration, login, `/auth/me`, protected frontend routes, bcrypt password hashing, short-lived JWT validation, and 401 session clearing. API resources consistently scope normal reads and writes by the authenticated user. | No password reset/change, account deletion, token refresh/revocation, or login/register throttling. Frontend persists JWT in `localStorage`. |
| 2 | Dashboard | **Partially working:** dashboard loads a personalized recommended-jobs preview. | Application totals, profile views, interview count, resume/profile strength, activity chart, and recent application rows are hardcoded sample values and are not fetched from the user's account. |
| 3 | User profile | **Partially working:** displays account name, email, creation date, and links to resume/job pages. | Read-only profile; no profile update endpoint or form. No broader career-profile fields are modeled. |
| 4 | Resume upload and management | **Working with constraints:** authenticated upload/list/read/delete; PDF extension, media type, signature, size, encryption/corruption checks; ownership checks; text extraction. Files use generated names and path resolution. | Local filesystem only; no OCR for scanned PDFs. Extracted text and analyses are not persisted as domain records. |
| 5 | Resume analysis | **Connected, provider-dependent:** explicit per-resume request to Gemini; structured Pydantic result and frontend loading/error/result states. | Live availability is blocked by the user-reported Gemini daily quota exhaustion (21/20). No analysis history is saved. |
| 6 | Job search | **Partially working:** page manages manually saved jobs, supports search/filter, detail, status update, delete, and resume matching. | The page does not itself query external boards; this is a saved-job manager. It downloads the entire job list; no server pagination or job-edit endpoint. |
| 7 | Saved jobs | **Working:** jobs are user-owned; creating a job also creates a `Saved` application row; update/delete/read operations are connected. | `GET /jobs/` has search filters but the frontend service does not send them; the page filters loaded results locally. |
| 8 | Resume-to-job matching | **Connected, provider-dependent:** requires an owned resume and saved job; returns structured skill/experience assessment and documented weighted score. | Requires Gemini and consumes quota; no persisted match history. Score is a heuristic based on AI-provided skill sets and experience rating, not a calibrated probability. |
| 9 | AI recommendations | **Connected, provider-dependent:** recommendations compare an owned resume with the user's own saved jobs; backend supports bounded `limit`/`offset`, frontend supports selection/filter/sort. | This is not a general external job recommendation feed; it requires saved jobs. Each eligible job is matched separately with Gemini, multiplying quota usage. Results are not persisted. |
| 10 | Application tracking | **Working:** tracker list is backed by persisted application rows and status updates. | No server pagination; frontend fetches all entries then filters locally. Available statuses are limited to Saved/Applied/Interview/Rejected/Offered. |
| 11 | AI Career Agent | **Connected, provider-dependent:** Gemini plans an answer or one of six tools; agent tool results are returned and rendered by the page. Errors and bounded inputs are handled. | One tool per request; discovery is synchronous. Conversation is only client-side and is not retained across reloads/devices. |
| 12 | AI cover letter generation | **Connected, provider-dependent:** generates an editable letter from an owned resume and saved job; user can create a Gmail draft from edited content. | Generated letters/draft metadata are not saved in application history. Gemini quota applies. |
| 13 | Gmail integration | **Implemented with configuration dependency:** OAuth start/callback, state hash + expiry/one-time consumption, PKCE, compose-only scope validation, encrypted refresh-token storage, and draft creation are present. | No frontend/API disconnect operation despite a backend disconnect service. Status intentionally returns no Gmail address. Requires valid deployment OAuth and encryption configuration. |
| 14 | Job-board discovery | **Partially implemented:** supports configured Greenhouse/Lever public board sources, extraction, normalization, filtering, deduplication, and saving discovered jobs. It is also reachable through the agent. | Both source settings were empty in the loaded local configuration, so the feature reports no configured sources. No discovery source was contacted during this audit. |
| 15 | Browser automation | **Implemented but not live-verified:** browser manager and Playwright workflow support controlled discovery with timeouts and bounded results. | Operational browser installation, source access, and deployment runtime were not exercised. Automation history is process-local, not durable/shared. |
| 16 | Settings and account management | **Missing/partial:** profile view and sign-out exist; Gmail connection state can be checked. | No settings route/page, profile edit, password change/reset, account deletion, or Gmail disconnect API/UI. Sidebar's “Account” area is only profile/logout. |

## 3. Detailed findings

Each finding includes observed behavior, expected behavior, root cause where identifiable, and a recommended next step.

### F-01 — Dashboard shows static sample account data

- **Feature / files:** Dashboard — `frontend/src/pages/DashboardPage.jsx`.
- **Priority:** **High**
- **Observed:** Four KPI cards contain fixed totals/percentages; the activity chart uses a fixed array; recent applications are a fixed three-item array. Only the recommended-jobs preview calls the backend.
- **Expected:** Dashboard metrics and recent applications should reflect the authenticated user's persisted data, or be explicitly labeled as sample/demo content.
- **Root cause:** No dashboard aggregation endpoint or frontend data integration exists; display values are literal constants.
- **Recommended fix:** Add an authenticated, user-scoped dashboard summary backed by applications/resumes/jobs, or remove/label unsupported metrics. Do not retain fabricated values as production account data.

### F-02 — CORS configuration is hardcoded and ignores the configured setting

- **Feature / files:** API deployment configuration — `backend/app/main.py`, `backend/app/core/config.py`.
- **Priority:** **High**
- **Observed:** `Settings.cors_origins` exists, but middleware allows only three localhost development origins. A deployed frontend origin will not work unless the code is changed.
- **Expected:** Runtime CORS origins should come from validated deployment configuration, with local origins limited to development.
- **Root cause:** Middleware uses a literal list rather than `settings.cors_origins`.
- **Recommended fix:** Wire the existing setting into middleware; validate allowed origins per environment and avoid broad production wildcards.

### F-03 — Known Gemini quota exhaustion disables live AI flows

- **Feature / files:** Gemini-backed modules — `backend/app/services/gemini.py`, `backend/app/api/v1/endpoints/resumes.py`, `jobs.py`, `recommendations.py`, `cover_letters.py`, `agent.py`; frontend AI pages/services.
- **Priority:** **High**
- **Observed:** Per the supplied issue, Gemini has returned HTTP 429 `RESOURCE_EXHAUSTED` after 21/20 daily requests. The integration maps 429 to a sanitized `ai_rate_limited` response. The SDK retry count is one attempt, and no live requests were made for this audit.
- **Expected:** AI-dependent features should explain unavailable quota clearly and must not imply successful generation. Product operation requires valid quota/capacity.
- **Root cause:** Provider quota is exhausted; recommendations and agent tool flows can each cause multiple independent model calls.
- **Recommended fix:** Resolve quota/model capacity operationally without changing credentials in source; add usage monitoring and user-visible retry guidance. Consider a server-side budget/cache or lower per-request model-call count. Do not add automatic retries that amplify quota consumption.

### F-04 — Login has no visible throttling or abuse control

- **Feature / files:** Authentication — `backend/app/api/v1/endpoints/auth.py`, `backend/app/services/auth.py`.
- **Priority:** **Medium**
- **Observed:** Login verifies credentials and returns a short-lived JWT, but there is no rate-limit or lockout mechanism in the inspected application code.
- **Expected:** Public credential endpoints should have deployment-backed abuse controls and monitored failure rates.
- **Root cause:** No rate-limiting component or service is wired to auth routes.
- **Recommended fix:** Add a shared, deployment-appropriate rate limiter for login and registration, with safe responses and operational monitoring; avoid in-process-only limits in multi-worker deployment.

### F-05 — Browser-stored bearer token increases impact of script injection

- **Feature / files:** Frontend session handling — `frontend/src/context/AuthContext.jsx`, `frontend/src/lib/api.js`.
- **Priority:** **Medium**
- **Observed:** The access token is stored under `access_token` in `localStorage` and attached to API requests. This matches the README behavior but means any successful same-origin script injection can read it.
- **Expected:** Session storage should minimize credential exposure and be paired with a deliberate XSS/security-header strategy.
- **Root cause:** The current SPA bearer-token design uses browser-readable persistent storage.
- **Recommended fix:** Prefer secure, HttpOnly, SameSite cookies with CSRF protections if architecture permits; otherwise retain short expirations and add a strong CSP/security-header policy at the serving layer. Do not claim browser credentials are never stored.

### F-06 — Gmail encryption configuration test depends on local `.env`

- **Feature / files:** Backend test isolation — `backend/tests/test_gmail_credentials.py`, `backend/app/core/config.py`, `backend/tests/conftest.py`.
- **Priority:** **Medium**
- **Observed:** Full test run: **175 passed, 1 failed**. `test_missing_or_invalid_encryption_configuration_fails_safely` expected a settings object with no Gmail encryption configuration to fail, but encryption configuration was loaded from the local `backend/.env`, so the “missing” case was accepted. The audit confirmed key-presence booleans only; no values were read or printed.
- **Expected:** Test fixtures for missing/invalid settings should be deterministic and independent of developer/deployment env files.
- **Root cause:** `Settings` loads `backend/.env` by default, while the test's “missing” object does not disable that source.
- **Recommended fix:** Construct that case with `_env_file=None` or isolate/monkeypatch the settings source for the test. Keep the environment-enabled production configuration behavior unchanged.

### F-07 — Job ownership migration has no existing-row backfill

- **Feature / files:** Database migration — `backend/alembic/versions/a388717434a3_add_job_ownership_and_applications.py`.
- **Priority:** **Medium**
- **Observed:** The migration adds non-null `jobs.user_id` without a default or data migration. The current model correctly requires ownership, but upgrading a database containing pre-existing jobs from the initial schema can fail.
- **Expected:** Existing rows must be assigned to a valid owner or the migration must explicitly stop with an actionable precondition before enforcing non-null ownership.
- **Root cause:** Migration assumes the old jobs table is empty when ownership is introduced.
- **Recommended fix:** Before deployment, determine whether any target database contains legacy jobs; prepare a reviewed backfill/cleanup migration appropriate to that data, then add/enforce the constraint. Do not run destructive migrations as part of this audit.

### F-08 — Automation history is volatile and process-local

- **Feature / files:** Discovery status/history — `backend/app/automation/automation_service.py`, `backend/app/api/v1/endpoints/automation.py`.
- **Priority:** **Medium**
- **Observed:** History is an in-memory `OrderedDict` with TTL/entry limits. Restarting the process loses records; multiple workers can return different status/history for the same run. Discovered jobs themselves are saved to the database.
- **Expected:** Run status/history should remain accessible across restarts and worker instances if advertised as an API capability.
- **Root cause:** No automation-run database model/table or shared store exists.
- **Recommended fix:** Persist run summaries/results in a shared durable store, or remove/limit status/history claims and keep the synchronous result as the only supported workflow.

### F-09 — Public job-board discovery is not configured locally

- **Feature / files:** Job discovery — `backend/app/core/config.py`, `backend/app/automation/job_discovery.py`, `backend/app/api/v1/endpoints/automation.py`.
- **Priority:** **Medium**
- **Observed:** Both Greenhouse and Lever source settings were empty in the loaded local configuration. The service therefore reports `source_unconfigured`; no live sources were contacted.
- **Expected:** Discovery should either be configured with approved public board identifiers in deployment or clearly report that discovery is unavailable.
- **Root cause:** Source lists are optional and have no configured entries in the current environment.
- **Recommended fix:** Configure only approved source identifiers for the target deployment and smoke-test each source under allowed access rules. Preserve the explicit unconfigured state; do not substitute fake listings.

### F-10 — Missing server-side pagination on jobs and applications

- **Feature / files:** API and frontend lists — `backend/app/api/v1/endpoints/jobs.py`, `applications.py`, `backend/app/services/jobs.py`, `frontend/src/services/jobService.js`, `frontend/src/pages/JobSearchPage.jsx`, `ApplicationsPage.jsx`.
- **Priority:** **Medium**
- **Observed:** `GET /jobs/` and `GET /applications/` do not expose limit/offset parameters. The jobs service can optionally limit internally, but the endpoint does not pass them. Frontend filters lists after loading all rows.
- **Expected:** Lists should be bounded and paginate as user data grows; returned totals should describe the requested page/filter consistently.
- **Root cause:** Pagination is not wired through endpoint schema/service/frontend for these collections.
- **Recommended fix:** Add bounded pagination to these existing endpoints without changing current response fields unnecessarily; update pages to request pages and preserve filters server-side.

### F-11 — Account/profile/settings lifecycle is incomplete

- **Feature / files:** Account UI/API — `frontend/src/pages/ProfilePage.jsx`, `frontend/src/routes/index.jsx`, `frontend/src/components/Sidebar.jsx`, `backend/app/api/v1/endpoints/auth.py`, `backend/app/api/v1/endpoints/gmail.py`.
- **Priority:** **Medium**
- **Observed:** Profile is read-only. There is no settings page, profile update, password reset/change, account deletion, or Gmail disconnect route/UI. A backend Gmail disconnect service exists but is not exposed by an endpoint.
- **Expected:** Account lifecycle controls should be explicit and consistent, including revoking/removing an integration credential.
- **Root cause:** These workflows are not implemented or connected to API routes.
- **Recommended fix:** Define the supported account lifecycle scope, then expose authenticated, ownership-checked operations and corresponding UI with confirmation/error states.

### F-12 — No saved history for AI outputs or agent conversations

- **Feature / files:** Resume analysis, cover letters, recommendations, agent — `backend/app/models/`, `backend/app/api/v1/endpoints/`, corresponding frontend pages.
- **Priority:** **Low**
- **Observed:** Resume analysis, match/recommendation results, cover letters, and AI-agent conversation history are returned for the immediate request only; no database models persist them. This is documented for several flows and may be intentional.
- **Expected:** If users expect repeatable reports or cross-device history, results should be explicitly saved with ownership and retention rules.
- **Root cause:** No history/persistence layer exists for these outputs.
- **Recommended fix:** Decide and document retention/product expectations before adding persistence; do not silently save sensitive resume-derived outputs.

### F-13 — Search, notifications, and profile-strength UI are decorative

- **Feature / files:** Shared layout — `frontend/src/components/Topbar.jsx`, `Sidebar.jsx`.
- **Priority:** **Low**
- **Observed:** Topbar search and notification buttons have no search/notification behavior; sidebar profile-strength display is fixed at 75%. These elements look interactive/data-driven.
- **Expected:** Interactive controls should navigate or perform an action; static values should be labeled as such or removed.
- **Root cause:** UI-only controls are not connected to a service or user state.
- **Recommended fix:** Wire them to real capabilities or render them as non-interactive placeholders only if clearly indicated.

### F-14 — CORS, storage, and deployment operations need production validation

- **Feature / files:** Deployment — `backend/app/main.py`, `backend/app/services/resumes.py`, `README.md`, `.gitignore`.
- **Priority:** **Medium**
- **Observed:** Resume files are stored locally; README itself says persistent storage is needed for deployment. Local `.env` and `uploads/` are excluded by `.gitignore`. No deployment manifests or CI workflows were found. No live DB/migration state, hosted API, OAuth callback, or browser deployment was validated.
- **Expected:** Production should use durable, access-controlled storage, explicit backup/retention policies, validated origins, secret-manager configuration, and repeatable deployment checks.
- **Root cause:** Current design/documentation primarily targets local development; production resources are external to this workspace.
- **Recommended fix:** Before release, validate the deployed storage/migration/CORS/OAuth configuration and add deployment smoke checks. Keep uploaded resumes out of source control and restrict storage access.

### F-15 — Resume-derived personal data is sent to Gemini on explicit requests

- **Feature / files:** AI privacy — `backend/app/services/gemini.py`, `backend/app/api/v1/endpoints/resumes.py`, `jobs.py`, `recommendations.py`, `cover_letters.py`.
- **Priority:** **Low**
- **Observed:** Explicit analysis/matching/recommendation/letter requests pass extracted resume and/or job text to the configured Google GenAI client. No live request was made for this audit.
- **Expected:** Users should be informed that personal resume content is processed by the configured external AI provider and be able to understand applicable retention/processing policy.
- **Root cause:** The provider integration is functional, but privacy/consent disclosures are not evident in the inspected UI/documentation.
- **Recommended fix:** Add a clear just-in-time notice and privacy documentation describing provider processing and retention; avoid logging or persisting raw prompt content.

## 4. Frontend/backend API integration

### Verified connected calls

- Authentication: `/auth/register`, `/auth/login`, `/auth/me`.
- Resumes: `/resumes/upload`, `/resumes/`, `/resumes/{id}`, `/resumes/{id}/analyze`, and delete.
- Jobs/applications: `/jobs/`, `/jobs/{id}`, create, delete, `/jobs/{id}/status`, `/jobs/{id}/match`, `/applications/`.
- Recommendations: `/recommendations/` with `resume_id`, `limit`, and `offset`.
- Agent: `/test` health check and `/agent/chat`.
- Cover letters/Gmail: `/cover-letters/generate`, `/gmail/status`, `/gmail/oauth/start`, and `/gmail/drafts`.

The request methods and paths above match the FastAPI routers inspected. The Axios client attaches bearer auth and centrally handles 401 responses. Backend errors use the common `{error: {code, message, issues?}}` form; page-level handling generally recognizes these responses. No confirmed broken endpoint URL or HTTP method was found.

### Present but not directly consumed by frontend

- `/automation/status/{id}`, `/automation/history`, and `/automation/results/{id}` are not called directly by the frontend. Agent-driven discovery uses `/agent/chat` and receives its synchronous tool result.
- `/health`, `/db-test`, and root API metadata are not used by current pages; `/test` is used by the agent page.
- `GET /jobs/` filtering parameters and `GET /applications/?status=...` are not used by the corresponding pages, which load all rows and filter client-side.
- No routes exist for profile update, account settings/deletion, password reset/change, Gmail disconnect, dashboard metrics, or saved AI-output history.

## 5. Database and migration assessment

- **Current entities:** `users`, `resumes`, `jobs`, `applications`, `gmail_oauth_states`, and `gmail_accounts`.
- **Relationships/ownership:** user-owned resumes, jobs, applications, OAuth states, and Gmail accounts are modeled. Endpoints/services filter by authenticated user IDs; job/application operations use both owner IDs. Cascading delete relationships are present.
- **Validation/indexes:** model constraints cover required strings and application status; ownership IDs and OAuth lookup/expiry/key-version fields are indexed. Gmail account refresh tokens are stored as ciphertext with nonce and key version.
- **Migration chain:** linear chain ends at `1f7d26c03a91`; `alembic heads/history` completed and showed a single head. The existing-row `jobs.user_id` backfill issue is detailed in F-07.
- **Missing domain persistence:** no tables for profile/career fields, resume-analysis results, match/recommendation history, cover-letter history, agent conversations, or automation runs.
- **Validation limits:** no database migrations were applied and no production/current database was queried. Model/migration review was static plus migration graph inspection.

## 6. Security assessment

### Positive controls observed

- Passwords are bcrypt-hashed with work factor 12; registration enforces a 12-character minimum and bcrypt byte limit.
- JWT decoding restricts the allowed algorithm and requires subject, issued-at, and expiration claims.
- Resume upload limits size, checks extension/media type/signature, uses random storage names, and verifies path containment. Resume access/deletion checks ownership.
- Gmail OAuth state is hashed, expires, and is consumed once; PKCE is enabled. Gmail refresh tokens use AES-GCM with per-user associated data and versioned keys; granted scopes are constrained to Gmail compose.
- Provider/OAuth error messages and logs are generally sanitized; callback query strings are removed from access logging.
- CORS allows a narrow localhost set rather than all origins, but the existing configurable setting is unused and deployment origins must be fixed (F-02).
- `.env` and uploads are ignored by the supplied `.gitignore`; values were not inspected. Two local PDF files were present under `backend/uploads/`; their contents were not read.

### Risks and controls not evidenced

- `localStorage` JWT exposure to same-origin script execution (F-05).
- No application-level login rate limit/lockout was found (F-04).
- No application-level security headers/CSP or production deployment policy was verified; these may be provided by an external host but must be checked.
- Resume files are local and not encrypted by the application at rest; storage ACLs, backup retention, and deletion guarantees depend on deployment configuration (F-14).
- No explicit user-facing disclosure for external Gemini processing was evident (F-15).
- No live OAuth/provider security test was attempted, as requested.

## 7. Frontend UX and accessibility

- **Navigation/layout:** authenticated routes are protected; mobile sidebar uses an overlay and responsive width/padding breakpoints. Main pages use responsive Tailwind layouts.
- **States:** resume, job, recommendations, applications, cover-letter, and agent workflows generally include loading/error/empty states. Dashboard static content has no meaningful account loading/error state because most content is not fetched.
- **Forms:** login/signup and job/cover-letter/resume flows include client validation, with server-side schemas as the authority. Profile/settings forms do not exist.
- **Accessibility:** visible labels, ARIA labels/status/alert roles, semantic headings, and keyboard-operable controls appear in many inspected paths. The dashboard's chart is decorative and does not provide equivalent underlying data. No automated accessibility test or screen-reader/keyboard audit was run.
- **Responsive verification:** responsive classes were reviewed, but no browser viewport rendering at mobile/tablet/desktop was performed. Build success is not a visual/responsive test.
- **Inactive UI:** topbar search and notifications and fixed profile-strength values are not connected (F-13).
- **Unused/duplicate components:** no definite duplicate feature component was confirmed; the feature pages reuse shared layout and visual components.

## 8. Testing results and coverage gaps

- **Backend:** `backend/.venv/Scripts/python.exe -m pytest -q` — **175 passed, 1 failed** in 68.02 seconds. Failure: `tests/test_gmail_credentials.py::test_missing_or_invalid_encryption_configuration_fails_safely`. The local `.env` configuration makes the missing-config test non-isolated (F-06).
- **Frontend production build:** `npm run build` in `frontend/` — **passed** with Vite 8.3.5; 2,136 modules transformed. The bundle-size output shows the main JS chunk at about 480 kB before gzip, so monitor bundle growth but this did not fail the build.
- **Frontend tests/lint:** no test, lint, or type-check scripts are defined in `frontend/package.json`; no frontend automated test suite was found.
- **AI tests:** backend Gemini tests are present and use mock/injected client responses; no live Gemini calls were made.
- **Coverage gaps:** no browser-level end-to-end tests, frontend unit/component tests, automated accessibility checks, production OAuth round trip, deployed job-board smoke test, migration-on-existing-data test, or current production database inspection.

## 9. Deployment readiness

**Status: Not ready without configuration and product-gap work.**

Blocking or release-relevant items:

1. Use configured CORS origins for the production frontend (F-02).
2. Resolve/monitor Gemini quota capacity before enabling live AI flows (F-03).
3. Configure permitted Greenhouse/Lever source identifiers if job discovery is a release feature (F-09).
4. Choose durable resume storage and verify backups, access controls, retention, and deletion (F-14).
5. Review and test the ownership migration against any database with existing job rows (F-07).
6. Add shared/durable automation state if history/status APIs are meant to be reliable across workers (F-08).
7. Add frontend/end-to-end coverage and make the backend test deterministic (F-06).
8. Configure OAuth URLs, secrets, browser runtime, and production security headers in the target host; these were not validated here.

## 10. Prioritized recommendations and suggested phases

### Priority order

1. **High:** remove misleading hardcoded dashboard data or replace it with user-scoped aggregates (F-01); wire CORS from deployment settings (F-02); ensure Gemini quota/capacity makes core AI paths available and user-visible when unavailable (F-03).
2. **Medium:** make settings tests env-independent (F-06); plan safe ownership migration for existing rows (F-07); add auth rate limits and decide session-token storage/security-header policy (F-04, F-05); configure actual approved discovery sources (F-09); choose durable automation storage or narrow its contract (F-08); add list pagination (F-10).
3. **Medium/Low:** define profile/account/Gmail lifecycle requirements and implement supported operations (F-11); document Gemini data processing (F-15); choose whether AI outputs/history should persist (F-12); remove or wire decorative controls (F-13).
4. **Before production:** validate persistent resume storage, deployment environment, OAuth callback configuration, production CORS/security headers, database migration behavior, and monitored health checks (F-14).

### Suggested implementation phases

- **Phase 16 — Reliability and truthful data:** dashboard aggregation, CORS configuration, quota-aware UX/observability, test environment isolation, and migration preflight/backfill plan.
- **Phase 17 — Scale and state:** server pagination, durable automation status/history (if required), and product decision on AI result/conversation retention.
- **Phase 18 — Account/security lifecycle:** auth throttling, session-storage/security-header decision, profile/password/account lifecycle, and Gmail disconnect/revocation UX.
- **Phase 19 — Production verification:** durable private resume storage, deployment/OAuth/browser smoke tests, frontend unit/E2E/accessibility coverage, and monitored release checks.

