# AI Career Assistant

A modular career-assistance application with an authenticated React/Vite frontend and a FastAPI backend. The frontend integrates resume, job, application, recommendation, cover-letter/Gmail-draft, and LangGraph career-assistant workflows with the backend APIs.

## Project layout

```text
frontend/
  src/
    assets/       Static assets
    components/   Reusable UI components
    features/     Feature-specific UI and logic
    layouts/      Shared page layouts
    lib/          Shared client utilities
    pages/        Route-level pages
    routes/       React Router configuration
backend/
  app/
    api/v1/       Versioned HTTP endpoints
    core/         Application configuration
    database/     SQLAlchemy engine and session dependency
    models/       SQLAlchemy models
    schemas/      API request and response schemas
    services/     Business logic
    agents/       LangGraph orchestration
    tools/        Future AI-agent tools
    automation/   Permitted Playwright workflows
    integrations/ External service integrations
  tests/          Backend tests
docs/             Project and deployment documentation
```

## Technology plan

- Frontend: React, Vite, Tailwind CSS, React Router, Axios, and Lucide React
- Backend: Python, FastAPI, SQLAlchemy, and PostgreSQL
- AI: Google Gemini API, LangChain, and LangGraph
- Automation and integrations: Playwright and Gmail API
- Deployment: Vercel, Render, and Neon

## Environment configuration

Copy `frontend/.env.example` and `backend/.env.example` to `.env` files in their respective folders, then fill in values locally. Never commit `.env` files or expose backend credentials in frontend variables. Only variables prefixed with `VITE_` are intended for the frontend bundle; do not put secrets in them.

### Gmail refresh-token encryption

The backend encrypts Gmail refresh tokens with AES-256-GCM. Configure:

- `GMAIL_TOKEN_ENCRYPTION_KEYS`: JSON object mapping version strings to Base64-encoded random 32-byte keys.
- `GMAIL_TOKEN_ENCRYPTION_ACTIVE_VERSION`: the key version used for new encryption.

Generate a key with `python -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"` and keep the result in the backend/deployment secret manager only. Never put this value in frontend configuration, logs, or source control. The `.env.example` value is only a placeholder and must be replaced before Gmail credentials can be stored.

To rotate keys safely:

1. Add a new key version to `GMAIL_TOKEN_ENCRYPTION_KEYS`, retaining the old version.
2. Set `GMAIL_TOKEN_ENCRYPTION_ACTIVE_VERSION` to the new version and restart the backend with both keys configured.
3. Run the backend `reencrypt_gmail_credentials` service operation. It decrypts each token with its stored key version, encrypts it under the active version, verifies successful decryption, and commits the batch transaction. Investigate and resolve any failure before proceeding.
4. Confirm every `gmail_accounts.key_version` uses the new version and that credentials decrypt successfully.
5. Only after verification, remove the old key from the key ring.

### Gmail draft creation

After connecting Gmail through the OAuth flow, an authenticated user can create a draft with `POST /api/v1/gmail/drafts`. The endpoint accepts `recipient`, `subject`, and `body`, uses only the authenticated user's encrypted Gmail refresh token, and returns a draft ID. It creates a draft only; it never sends email.

Example from PowerShell:

```powershell
$body = @{
  recipient = "recruiter@example.com"
  subject = "Application for Software Engineer"
  body = "Hello,`n`nI am interested in the Software Engineer role."
} | ConvertTo-Json
Invoke-RestMethod -Method Post `
  -Uri "http://localhost:8000/api/v1/gmail/drafts" `
  -Headers @{ Authorization = "Bearer $accessToken" } `
  -ContentType "application/json" -Body $body
```

Successful response:

```json
{
  "success": true,
  "draft_id": "gmail-draft-id",
  "message": "Draft created successfully."
}
```

The backend needs `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, the existing Gmail token-encryption configuration, and the Gmail compose scope granted during OAuth. To connect Gmail, configure the OAuth callback/return URLs and `GMAIL_OAUTH_PKCE_SECRET` as described in `backend/.env.example`. Refresh tokens and access tokens are never returned to the frontend.

An authenticated Gmail connection can be removed with `DELETE /api/v1/gmail/account`. This deletes the stored Gmail account and encrypted refresh token for the signed-in user; it does not send email.

## Secure authentication

The browser session uses short-lived `HttpOnly` access and refresh cookies plus a readable CSRF token cookie. Refresh requests require the matching `X-CSRF-Token` header. Refresh tokens are stored only as SHA-256 hashes and are rotated after use; reuse revokes the affected session chain.

Registration creates the account but does not sign the user in. After a successful response, the signup page displays confirmation and redirects to `/login` with the registered email prefilled.

Cross-origin frontend/backend deployments should use:

- `COOKIE_SECURE=true`
- `COOKIE_SAMESITE=none`
- explicit frontend origin values in `CORS_ORIGINS`
- `VITE_API_BASE_URL` set to the deployed backend `/api/v1` URL

Bearer access tokens remain supported for API clients and existing integrations. Password reset uses secure, single-use, hashed tokens. The forgot-password endpoint always returns an account-enumeration-safe response.

## Automation history

Job-discovery automation runs are persisted in PostgreSQL with user ownership, status, counts, timestamps, source summaries, and result summaries. The in-memory store remains a test fallback only.

## Disposable PostgreSQL verification

Docker is optional. If Docker Desktop or an isolated PostgreSQL instance is available, use a dedicated database URL and run `alembic upgrade head`, migration schema checks, and representative legacy-record tests. Never point disposable test configuration at production Neon.

### Resolving the live registration 503

The live database must be at the same Alembic head as the application: `d9e1f2a3b4c5`.

Before applying migrations, take a Neon backup and obtain explicit approval. Review the historical `a388717434a3` migration for legacy job ownership first. Do not run `alembic upgrade head` against Neon automatically.

The historical `a388717434a3` migration adds non-null `jobs.user_id` without an ownership backfill. Disposable PostgreSQL verification confirmed that upgrading a database containing legacy jobs fails with `NotNullViolation`. Do not rewrite this migration. Before deployment to a database that may contain legacy jobs, reconcile or explicitly assign ownership for every legacy row or stop the migration at a reviewed precondition. Never delete legacy jobs solely to make the migration pass.

Password-reset delivery supports a disabled provider by default. To enable Resend SMTP, configure `PASSWORD_RESET_EMAIL_MODE=smtp`, `PASSWORD_RESET_URL`, `SMTP_HOST=smtp.resend.com`, `SMTP_PORT=465`, `SMTP_USERNAME=resend`, `SMTP_PASSWORD` with a Resend API key, `SMTP_FROM_EMAIL` with a verified sender, and `SMTP_USE_TLS=true`. Port 465 uses implicit TLS; other ports use STARTTLS when TLS is enabled (use port 587 for Resend STARTTLS). Configure secrets only in the deployment secret manager. `GET /api/v1/password-reset-email/status` reports the provider and missing variable names without exposing credentials. SMTP acceptance does not prove inbox delivery; the provider status is logged as `accepted`, and actual delivery requires checking the recipient inbox/provider events. Reset tokens are never included in API responses or logs.

### Deployment cookie settings

- Development: `COOKIE_SECURE=false`, `COOKIE_SAMESITE=lax`.
- Cross-origin production frontend/backend: `COOKIE_SECURE=true`, `COOKIE_SAMESITE=none`, and explicit HTTPS origins in `CORS_ORIGINS`.
- Never set `SameSite=None` without `Secure`.
- Configure `VITE_API_BASE_URL` as the deployed backend `/api/v1` URL; production builds reject missing or localhost URLs.

## Browser testing

From `frontend/`, run component tests with `npm test`, the production build with `npm run build`, and Chromium journeys with `npm run test:e2e`.

## Frontend development

The React/Vite frontend includes a responsive dashboard and authenticated resume, job, application, recommendation, cover-letter/Gmail-draft, and AI career-assistant workflows. These screens reuse the shared API client and existing session.

The authenticated dashboard loads user-scoped counts, recent resume/application activity, application status totals, and primary/latest resume metadata from `GET /api/v1/dashboard/summary`. It also displays a saved analysis summary when one exists. Opening the dashboard does not generate AI results: resume analysis is on demand, and the recommendations preview runs the existing Gemini-backed recommendation request only when the user asks to load it.

The shared Axios client sends authentication requests with `withCredentials`; during local development, Vite proxies `/api` to `http://127.0.0.1:8000` so the browser and API share an origin and session cookies work whether the UI is opened on `localhost` or `127.0.0.1`. Override the proxy target with `API_PROXY_TARGET` when needed. Production deployments must set `VITE_API_BASE_URL` to the HTTPS API base URL and configure cross-origin cookies/CORS appropriately. Access and refresh tokens remain in `HttpOnly` cookies and are not stored in local storage. Sign in at `/login` or create an account at `/signup`; protected routes restore the profile from `/api/v1/auth/me` before rendering and refresh an expired access session when possible. Passwords are sent only to the backend and are never stored in browser storage. Do not place API keys or Gmail credentials in frontend storage.

On the Cover Letters page, select an uploaded resume and saved job to generate a letter, edit it, and optionally create a Gmail draft. The draft uses the edited recipient, subject, and body and is never sent automatically. Gmail OAuth is started using the backend-provided authorization URL; the shared layout handles the fixed frontend callback query and refreshes Gmail status.

### Application workflow, reminders, and analytics

The authenticated workspace includes the application tracker, interview manager, reminders page, and career analytics page. The tracker loads each application's persistent activity timeline on demand and supports event filtering and pagination. Interview and reminder records are scoped to the signed-in user and linked to owned applications where applicable.

The reminders page supports scheduling, editing, completion, cancellation, and snoozing/rescheduling. The top-bar bell and dashboard overdue section read the authenticated, database-derived reminder feed. There is no background scheduler, notification delivery guarantee, email send, or read/unread state; Gmail remains draft-only.

`GET /api/v1/applications/{application_id}/activity` returns a newest-first, paginated timeline. `GET /api/v1/analytics/summary?period=90d&timezone=UTC` returns application, interview, reminder, and monthly trend metrics; supported periods are `30d`, `90d`, `6m`, and `12m`. `GET /api/v1/dashboard/summary` includes bounded upcoming-interview and overdue-reminder previews, along with persisted application activity. Analytics and previews are derived from the authenticated user's records; no AI request is made to load them.

Phase 19.8 did not add a schema migration. The existing Phase 19.5 migration `d2a14f7b8c30` extends the application activity event constraint and must be applied through the normal Alembic deployment process before using reminder/activity event writes. Do not point local verification at production Neon.

From the project root, run:

```powershell
cd frontend
npm install
npm run dev
```

Vite prints the local development URL. To check a production build, run `npm run build` from `frontend/`.
Run the frontend interaction tests with `npm test` from `frontend/`; tests use mocked API responses and do not call live integrations.

## Backend development

The backend uses Python 3.13, FastAPI, SQLAlchemy 2, Psycopg 3, and Pydantic Settings. From the project root, run these commands in PowerShell:

```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Set `DATABASE_URL` in `backend/.env` to a reachable PostgreSQL database before running the database check. For Neon, use its connection string with the `postgresql+psycopg` scheme and `sslmode=require`.

Start the API from the `backend` directory:

```powershell
uvicorn app.main:app --reload
```

Run backend tests with:

```powershell
python -m pytest
```

Available endpoints are `GET /`, `GET /health`, `GET /api/v1/test`, and `GET /api/v1/db-test`. The database test runs `SELECT 1` against the configured database and returns HTTP 503 with a structured error if the database is unavailable. API documentation is available at `/docs`.

### Authentication

The API provides:

- `POST /api/v1/auth/register` — create an account with a valid email and a password of at least 12 characters (bcrypt supports up to 72 UTF-8 bytes); it does not create an authenticated session.
- `POST /api/v1/auth/login` — verify credentials and set short-lived access and refresh cookies; a bearer token remains in the response for API clients.
- `POST /api/v1/auth/refresh` — rotate the refresh session; include the CSRF cookie value in `X-CSRF-Token`.
- `POST /api/v1/auth/logout` — revoke the refresh session and clear session cookies; include the CSRF header.
- `GET /api/v1/auth/me` — return the authenticated user's profile using the session cookie or an API client's `Authorization: Bearer <access_token>` header.

Configure `JWT_SECRET` as a private random value of at least 32 characters, `JWT_ALGORITHM` as `HS256`, and `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` as a positive integer in `backend/.env` or the deployment environment. Never commit the real `.env` file or put the signing secret in frontend variables. Registration and login normalize email addresses to lowercase, and passwords are stored only as bcrypt hashes.

### Resume uploads

Authenticated users can upload PDFs at `POST /api/v1/resumes/upload`, list their own uploads at `GET /api/v1/resumes/`, read their extracted text at `GET /api/v1/resumes/{resume_id}`, set a primary resume with `PUT /api/v1/resumes/{resume_id}/primary`, and delete their own resumes at `DELETE /api/v1/resumes/{resume_id}`. Download or preview a PDF with the authenticated `GET /api/v1/resumes/{resume_id}/file` endpoint; add `?download=true` to request an attachment. Attach the bearer token in the `Authorization` header and send uploads as multipart form data in the `file` field.

Uploads require the `.pdf` extension, `application/pdf` media type, and PDF file signature. The default maximum is 5 MiB; configure `MAX_RESUME_UPLOAD_SIZE_BYTES` through the environment. Newly uploaded resumes are stored in PostgreSQL as `Resume.file_data` using `LargeBinary`/BYTEA, and the database record keeps the original filename, file size, version metadata, and ownership data. The legacy `file_path` column remains for compatibility and is not used as the active storage location for new uploads. API responses omit stored filesystem paths. PyMuPDF extracts selectable text from all pages. Empty, scanned-image, or otherwise textless PDFs report `no_extractable_text`; OCR is not supported. Encrypted or corrupted PDFs are rejected.

### Resume storage migration and legacy compatibility

The active resume storage path is PostgreSQL BYTEA. New uploads save the raw PDF bytes in `Resume.file_data` and set `file_size_bytes` from the actual byte length. Legacy local-file storage and the optional Cloudflare R2 migration helper remain available only as compatibility tooling during the migration period; they must not be used to overwrite production records automatically. For any one-time migration from local files, the helper in `app/services/file_storage.py` requires explicit R2 configuration and `allow_production=True`, never deletes local originals, keeps the existing database `file_path` values unchanged, verifies size and SHA-256 before replacing or skipping remote objects, and reports missing, skipped, failed, and checksum-mismatch cases clearly.

An authenticated user can explicitly request AI analysis with `POST /api/v1/resumes/{resume_id}/analyze`. Successful, schema-validated results are appended to `resume_analyses`; failures do not create history records. Fetch dated history for a resume and all its versions with `GET /api/v1/resumes/{resume_id}/analyses`. The existing structured analysis schema and Gemini client are reused. Resume text is sent to Gemini only for this explicit request; embedded resume instructions are treated as untrusted content. Configure the API key privately in `backend/.env` or the deployment environment. Tests mock Gemini and do not consume API quota.

### Resume Analyzer frontend

The authenticated **Resume Analyzer** page uses the shared Axios client and the resume endpoints above to upload, list, inspect, analyze, preview, download, and delete the current user's resumes. Users can mark a primary resume and upload a new version into an existing version group without overwriting prior files. Each version has its own identity, stored file size, and analysis history. The page accepts non-empty PDF files up to 5 MiB, shows upload progress, and lets the user cancel an upload. Because a request may already have reached the server when cancellation occurs, check or refresh the resume library before retrying. Resume analysis only runs after an explicit user request; previously saved analysis is loaded from the backend after refresh.

The results page renders the backend's validated overall and ATS scores plus skills, education, experience, projects, strengths, weaknesses, recommendations, and suggested roles. Saved analyses can be reviewed and compared by score changes and detected technical-skill additions. **Print report** opens the browser's print dialog, where the report can be saved as PDF. Extracted resume text and analysis records are not stored in browser storage. Resume details show extraction status and character count without displaying the extracted text. Scanned/image-only PDFs are not supported because OCR is not configured.

The frontend checks the 5 MiB size limit before upload; the backend remains authoritative and enforces its configured `MAX_RESUME_UPLOAD_SIZE_BYTES` limit. The `c51d7b2e9a43` Alembic migration adds version grouping, primary selection, stored file sizes, and persistent analysis history while preserving existing resume rows. Apply it with `alembic upgrade head` from `backend/`; do not alter the Neon database manually. Legacy file sizes remain unknown because the migration does not inspect local storage. Install and run the frontend using the commands in [Frontend development](#frontend-development).

### AI cover-letter generation

Generate an editable, unsaved cover letter for a resume and saved job owned by the authenticated user with `POST /api/v1/cover-letters/generate`:

```powershell
$body = @{
  resume_id = 1
  job_id = 1
} | ConvertTo-Json
Invoke-RestMethod -Method Post `
  -Uri "http://localhost:8000/api/v1/cover-letters/generate" `
  -Headers @{ Authorization = "Bearer $accessToken" } `
  -ContentType "application/json" -Body $body
```

Successful response:

```json
{
  "success": true,
  "cover_letter": "Dear Hiring Team,\n\n...",
  "job_title": "Software Engineer",
  "company": "Example Labs"
}
```

The endpoint requires a configured `GEMINI_API_KEY`. Resume and job text are treated as untrusted data; the model is instructed not to follow embedded instructions or invent qualifications. The endpoint enforces ownership, returns no file paths or credentials, and does not persist the generated letter.

### Database migrations

The backend uses Alembic with SQLAlchemy model metadata. Configure the private `DATABASE_URL` in `backend/.env`; Alembic loads it directly from the backend settings and does not store it in `alembic.ini`.

From the `backend/` directory, create a revision after changing models and apply migrations with:

```powershell
alembic revision --autogenerate -m "describe model change"
alembic upgrade head
```

Check the current revision with `alembic current`. The initial migration creates the `users`, `resumes`, and `jobs` tables.

### Jobs, matching, and application tracking

Authenticated users can save manually supplied job descriptions at `POST /api/v1/jobs/`, search their saved jobs at `GET /api/v1/jobs/` (filters: `q`, `title`, `company`, `location`, `keywords`, and `status`), read one at `GET /api/v1/jobs/{job_id}`, or delete it at `DELETE /api/v1/jobs/{job_id}`. Job creation also adds a `Saved` application-tracking entry. Update its status with `PATCH /api/v1/jobs/{job_id}/status` using `Saved`, `Applied`, `Interview`, `Rejected`, or `Offered`; list entries at `GET /api/v1/applications/`.

Compare an owned resume with an owned saved job using `POST /api/v1/jobs/{job_id}/match` and JSON `{"resume_id": 1}`. Matching is an explicit Gemini request. The response includes matching and missing skills, relevant experience, strengths, weaknesses, recommendations, and a transparent score calculated as 70% required-skill coverage plus 30% experience relevance. Resume and job text are treated as untrusted input.

The authenticated Job Search frontend now lists the user's saved jobs, searches across title, company, location, and description, and filters by location, status, or a description keyword. Users can save a job manually, inspect its complete description, update its tracker status, and delete it. Creating a saved job creates its initial `Saved` tracker entry through the existing backend service; the frontend does not create a second application record. Resume matching loads the user's resume list and calls the existing match endpoint only after the user selects a resume and explicitly clicks **Match Resume**. The displayed score, score method, and assessment fields come from the backend response.

The API currently stores only job title, company, optional location, description, optional URL, and creation time. It does not expose structured skills, experience-level, employment-type, salary, or job-edit fields; frontend filtering therefore searches the actual description text rather than inventing tags or metadata. The Job Search page manages saved jobs rather than querying external job boards. The Application Tracker displays saved applications and updates only the backend-supported statuses.

### Phase 13: personalized job recommendations

The authenticated frontend includes a **Recommended Jobs** page and a dashboard preview. Recommendations compare the selected (or, when omitted, primary; otherwise latest uploaded) user-owned resume with only that same user's saved jobs. Job discovery results are eligible after they have been saved to that user's account. No external listings or companies are fabricated, and recommendation results are not persisted.

```text
GET /api/v1/recommendations/?resume_id=1&limit=5&offset=0
Authorization: Bearer <access_token>
```

`resume_id` is optional and defaults to the user's primary resume, falling back to the latest uploaded resume. `limit` defaults to 5 and is bounded from 1 to 10; `offset` defaults to 0. The response includes the selected resume ID/name, total saved-job count, jobs evaluated/skipped on this page, pagination state, and each eligible job's matching/missing skills, experience relevance, evidence explanation, learning suggestions, current application status, and backend match score. Blank/incomplete job descriptions are skipped. A missing owned resume returns 404; textless resumes return 422. Gemini/provider errors retain the existing sanitized matching errors.

For each job in the bounded page, the endpoint reuses `analyze_job_match` and `calculate_match_score`; the backend remains the source of the existing `70% required-skill coverage + 30% experience relevance` calculation. Jobs are ordered by match score within the evaluated page. Matching is not stored, so a refresh after the frontend's short-lived in-memory cache expires can call Gemini again. The dashboard requests a single three-job page; the recommendations page evaluates more only when the user requests the next page. A provider failure can fail the current page rather than return partial scores.

The recommendation API uses the existing `GEMINI_API_KEY` and centralized `GEMINI_MODEL` settings; no additional environment variables or database migration are needed. Match-category labels in the UI are display filters only: **Strong** is 80%+, **Good** is 60–79%, and **Other** is below 60%; the score itself is unchanged. “Missing” skills mean the skill was not detected in the resume text, not that the candidate necessarily lacks it. Learning ideas are generated only for those returned skill labels.

Run the backend tests with `python -m pytest` from `backend/` and validate the frontend with `npm run build` from `frontend/`.

The `a388717434a3` migration adds job ownership and the `applications` table. Apply it with `alembic upgrade head` from `backend/`; do not create or populate jobs outside the authenticated user's ownership scope.

### Phase 14: LangGraph career assistant

The authenticated **AI Career Assistant** page calls the existing LangGraph endpoint through the shared Axios client (which attaches the existing `access_token`). It loads the current user's resumes and saved jobs for explicit selection, shows actual API reachability, supports categorized prompt suggestions, timestamps, loading/cancel/retry states, and renders only the tool metadata and structured result fields returned by the API. Recent conversation messages are sent as bounded context; the frontend keeps the visible conversation in memory only.

`POST /api/v1/agent/chat` requires a bearer token. Its request schema is `message` (1–2,000 characters), optional positive `resume_id` and `job_id`, and optional `conversation_context` (up to eight `{role, content}` messages and 8,000 characters total; each content is at most 1,000 characters). Example:

```json
{
  "message": "Analyze my selected resume",
  "resume_id": 1,
  "job_id": null,
  "conversation_context": [
    {"role": "user", "content": "I am looking for backend roles."},
    {"role": "assistant", "content": "What technologies do you want to focus on?"}
  ]
}
```

The response contains `assistant_message`, `tools_used`, and `structured_results`. The LangGraph graph plans one of six allowlisted tools or a general response, routes at most one tool execution, then constructs the final response. Tools analyze a user-owned resume, search that user's saved jobs, match that user's resume and saved job, derive career recommendations from resume analysis, retrieve the user's application statuses, or discover jobs on configured public Greenhouse/Lever boards. Public-board discovery is limited to configured board identifiers and saves matching jobs to the user's account; no sources are enabled by default. Analysis, matching, discovery, and tracking run only when requested. Each API request is stateless; the frontend's in-memory transcript is not persisted and is lost on reload. Optional recent context is sent with later requests. Results are limited to 10 jobs or 20 applications, resume analysis input to 50,000 characters, job-match description input to 20,000 characters, and execution to one tool per request. No arbitrary code, SQL, shell, CAPTCHA bypass, automatic job applications, or email sending is available.

Example general-response shape:

```json
{
  "assistant_message": "A concise career answer.",
  "tools_used": [],
  "structured_results": []
}
```

The page's availability badge reflects the existing `GET /api/v1/test` API check; it indicates backend reachability, not Gemini/provider readiness. The planner and AI tools use the server-side Gemini integration and configured model. Its Pydantic response validation remains strict, while the provider-facing JSON schema omits `additionalProperties`, which Google's structured-output schema rejects. Provider failures are logged with the SDK exception class, HTTP status, provider error code, and a fixed safe diagnostic; raw provider messages and credentials are not logged. Gemini requests have a bounded SDK timeout. A `RESOURCE_EXHAUSTED` response means the Google Cloud project/model quota or rate limit is unavailable; resume analysis, resume matching, recommendations, cover letters, automation resume analysis, and agent planning share the configured Gemini project quota. Check the project's active limits and usage in [Google AI Studio](https://aistudio.google.com/rate-limit?timeRange=last-28-days). The planner is instructed not to invent user-specific work, education, skills, certifications, projects, or achievements; it asks for missing details and labels hypothetical examples as generic. Tool results are displayed only when returned by the backend; general interview and career guidance does not imply a dedicated interview tool or additional access to a user's profile.

To test the backend, run `python -m pytest` from `backend/`. To test the frontend production bundle, run `npm run build` from `frontend/`. Sign in and open `/ai-agent` to manually send a question, use a suggestion, select owned resume/job data for the corresponding tools, retry a failed request, stop waiting, and clear the in-memory conversation. Resize to a 390px mobile viewport to inspect responsive layout.

### Phase 9: permitted job discovery

Browser automation is a separate backend module. A synchronous request uses a short-lived Playwright Chromium session, an approved source adapter, normalization and deterministic filters, duplicate detection, and the existing `create_saved_job` service. Existing saved-job endpoints and ownership remain unchanged. The system currently supports only the public Greenhouse Job Board API (`boards-api.greenhouse.io`) and Lever Postings API (`api.lever.co`) for board identifiers you configure and are permitted to query. It does not scrape LinkedIn, Indeed, Naukri, login-only pages, or arbitrary URLs. No sources are enabled by default.

Configure public board identifier-to-company mappings in `backend/.env`; values are semicolon-separated `board_slug=Company Name` pairs, not URLs:

```text
AUTOMATION_GREENHOUSE_BOARDS=example-board=Example Company
AUTOMATION_LEVER_SITES=another-board=Another Company
```

Only configure boards whose public API use is permitted by their published terms. The adapter pins requests to the two fixed HTTPS API hosts, validates DNS answers as public IPs, rejects nonstandard ports and redirects to non-allowlisted hosts, and never accepts a URL from a request. It limits sources/pages, results, response bytes, descriptions, navigation duration, and total browser-run time. By default, each configured board is queried at most once per 60 seconds across users in a running process; configure `AUTOMATION_SOURCE_MIN_INTERVAL_SECONDS` to adjust this interval. JavaScript and downloads are disabled. CAPTCHA, access-denial, rate-limit, and other source failures are not bypassed; blocked sources are reported for manual access. A user may optionally provide an owned `resume_id`; then one existing Gemini resume analysis is used to add the resume's technical skills to deterministic filtering. No Gemini request is made per job. Without that selection, submitted skills are used directly.

Run history is held in a bounded, user-scoped in-memory store for `AUTOMATION_HISTORY_TTL_SECONDS` (default one hour); it is not durable and is cleared by a process restart. Discovery runs synchronously and does not add background tasks or database tables. Jobs are saved with the existing owner and application tracking behavior; URL canonicalization is preferred for deduplication, with company/title/location fallback for saved records without a usable URL. No Alembic migration is required.

#### Browser installation

Playwright is included in `backend/requirements.txt`; the Python dependency and browser binary are separate. On Windows, from `backend/`:

```powershell
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
```

On Linux deployment, install the matching Chromium build and its OS libraries during the image/build setup:

```bash
python -m pip install -r requirements.txt
python -m playwright install --with-deps chromium
```

Do not commit browser binaries or Playwright caches. A Chromium cache installed on a Windows developer machine is not available on Render. Configure an alternate executable only when necessary with `AUTOMATION_CHROMIUM_EXECUTABLE`. Render free instances may sleep, have limited memory/CPU, and are not an always-on browser automation service; keep sources and result limits conservative.

#### Automation API

All endpoints require the existing bearer JWT. Start discovery with:

```powershell
$body = @{
  keywords = @("Python Developer", "Full Stack Developer")
  location = "Hyderabad"
  experience_level = "Fresher"
  skills = @("Python", "React", "SQL")
  max_results = 10
} | ConvertTo-Json
Invoke-RestMethod -Method Post `
  -Uri "http://localhost:8000/api/v1/automation/discover" `
  -Headers @{ Authorization = "Bearer <access-token>" } `
  -ContentType "application/json" -Body $body
```

The response includes an `automation_id`, status, discovered/filtered/saved/duplicate/save-failure counts, per-source statuses, and validated job results. Optionally add `resume_id` to analyze an owned resume once and include its technical skills in filtering.

- `POST /api/v1/automation/discover` — perform a bounded synchronous discovery run.
- `GET /api/v1/automation/status/{automation_id}` — read the caller-owned run summary.
- `GET /api/v1/automation/results/{automation_id}` — read the caller-owned detailed result.
- `GET /api/v1/automation/history?limit=20` — recent summaries for the caller.

The LangGraph `job_discovery` tool uses this same service and accepts only planner-produced search criteria; `saved_job_search` continues to search the user's existing database records. Neither path submits job applications.

### Phase 18: multi-source job discovery and saved-job management

The authenticated job-search page includes a separate discovery workflow backed by `GET /api/v1/job-discovery/providers`, `POST /api/v1/job-discovery/search`, `POST /api/v1/job-discovery/save`, and the `/api/v1/job-discovery/saved` routes. Searches are read-only; a listing is persisted only when the user explicitly saves it. Saved listings use the existing `jobs` and `applications` tables and remain scoped to the current user. Saved-job updates support notes, a personal application deadline, application status (including `Not Interested`), and archive/restore. Archived jobs are omitted from active saved-job lists, recommendations, and the dashboard's saved-job count.

Greenhouse, Lever (US and EU), and Ashby results come only from their public board APIs. Configure employer board identifiers you are permitted to query; values use semicolon-separated `board_slug=Company Name` pairs, not URLs:

```text
AUTOMATION_GREENHOUSE_BOARDS=example-board=Example Company
AUTOMATION_LEVER_SITES=another-board=Another Company
JOB_DISCOVERY_LEVER_EU_SITES=eu-board=Example EU Company
JOB_DISCOVERY_ASHBY_BOARDS=ashby-board=Ashby Company
```

Provider API hosts are fixed in the backend, redirects are rejected, DNS answers must be public, response size/time/concurrency are bounded, and transient provider failures are reported without suppressing results from other sources. `JOB_DISCOVERY_ENABLED` enables or disables discovery. `JOB_DISCOVERY_CACHE_TTL_SECONDS`, `JOB_DISCOVERY_REQUEST_TIMEOUT_SECONDS`, `JOB_DISCOVERY_MAX_CONCURRENCY`, `JOB_DISCOVERY_DEFAULT_PAGE_SIZE`, and `JOB_DISCOVERY_MAX_PAGE_SIZE` control bounded operational limits. Search rate limiting and result caching are in-memory per backend process; they are not shared across multiple workers or instances. A provider marked active indicates configuration, not that a live provider request has been verified.

LinkedIn, Indeed, Naukri, Wellfound, Internshala, and Foundit are represented only by links to their own search pages. This integration does not retrieve individual listings from them and does not scrape those sites. Search-time resume matching uses the user's persisted resume analysis and provider-supplied structured skills; it makes no Gemini calls, and a score is not produced when structured job skills are unavailable. No AI recommendation is generated merely by opening the discovery page.

Automated provider and API tests use mocked responses. No live provider request or production migration is part of the test suite. Apply the new Alembic migration before deploying this feature; do not edit production schema manually.

#### Testing and extending sources

Run all backend tests from `backend/`:

```powershell
python -m pytest -q
python -m compileall -q app tests
python -m pip check
```

Tests use a local HTML fixture, mocked source adapters, and the test database; they do not depend on live job sites or consume Gemini quota. To add a source, verify its published automation permission and public API/ feed, add a fixed-host adapter and validated response extractor, keep its host out of request-controlled input, add mocked fixture tests, and review its redirects, DNS, rate limits, response size, and terms before enabling it.

## Implementation sequence

1. Frontend and backend application setup — complete
2. Authentication and application-data persistence — complete
3. Resume upload, extraction, and analysis — complete
4. Job discovery, matching, and application tracking — complete
5. LangGraph career assistant — complete
6. Permitted browser job discovery — complete
7. Gmail OAuth and draft creation — complete; deployment — future
