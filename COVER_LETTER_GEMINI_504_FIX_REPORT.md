# Gemini Cover-Letter 504 Fix Report

## Root cause

The effective Gemini model is `gemini-3.8-flash`. Before this fix, the shared
Gemini SDK client used a 110,000 ms HTTP timeout and one SDK attempt. The
observed `status_code=504` was a Gemini provider HTTP 504. A locally raised
`httpx` timeout was also possible, but the prior service handling mapped both
conditions to a generic 502 response, so callers could not distinguish them.
The frontend Axios client timed out after 15 seconds, which could stop waiting
before the backend completed its provider request.

The cover-letter path now has its own configurable timeout and retry budget.
Other Gemini operations retain the shared client's previous 110,000 ms timeout
and SDK retry setting.

## Files changed

- `backend/app/core/config.py` — added `gemini_cover_letter_timeout_ms`, default
  30,000 ms, constrained to 1,000–30,000 ms.
- `backend/.env.example` — documents `GEMINI_COVER_LETTER_TIMEOUT_MS=30000`.
- `backend/app/services/gemini.py` — applies the cover-letter timeout, retries
  bounded transient failures, and maps errors to safe status codes/messages.
- `backend/tests/test_cover_letters.py` — adds provider retry, sanitization,
  timeout, malformed response, retry guidance, and client-timeout tests.
- `frontend/src/pages/CoverLetters.jsx` — maps provider and network errors to
  specific messages, uses a 65-second request timeout for generation, and
  provides a Retry action without clearing the selected resume or saved job.
- `frontend/src/pages/CoverLetters.test.jsx` — adds retry, selection-retention,
  provider-message, and network-error tests.

## Timeout and retry configuration

- Effective model observed: `gemini-3.8-flash`.
- Cover-letter provider timeout: 30,000 ms by default; configurable through
  `GEMINI_COVER_LETTER_TIMEOUT_MS` within the 1,000–30,000 ms range.
- Maximum attempts: 2 total (one retry).
- Retryable failures: provider HTTP 504, 503, and 429, and HTTP transport/time-out
  exceptions.
- Backoff: exponential base with jitter. Provider `Retry-After` or structured
  retry guidance is honored when it is at most 2 seconds. If the advised wait is
  longer, the service returns the error without retrying.
- Worst-case configured provider/retry budget: approximately 62 seconds. The
  generation request uses a 65-second Axios timeout to leave a small response
  margin.
- Permanent request errors and invalid API keys are not retried. Malformed
  provider responses are rejected without another generation request.

## Error behavior

| Condition | HTTP status | Safe frontend message |
|---|---:|---|
| Gemini or backend request timeout | 504 | Gemini took too long to respond. Please retry. |
| Gemini unavailable / transport failure | 503 | Gemini is temporarily unavailable. |
| Quota or rate limit | 429 | Gemini request quota or rate limit reached. |
| Generation request has no HTTP response | — | Check your backend connection. |

Provider response bodies, resume/job content, and credentials are not included
in user-facing errors or failure logs. Generation still uses the selected
resume and saved job; generated text remains editable, and copy, regenerate,
and Gmail draft creation behavior is unchanged. Gmail remains draft-only.

## Verification results

- Focused backend cover-letter tests: **26 passed**.
- Complete backend suite: **258 passed**.
- Focused frontend cover-letter tests: **4 passed**.
- Complete frontend suite: **15 passed across 6 test files**.
- Frontend production build: **passed**.
- Python compile check (`compileall` for `app` and `tests`): **passed**.
- No live Gemini requests were made. No production Neon access or database
  migration was performed.

## Remaining manual verification

1. After Gemini quota is available, make one controlled generation request and
   verify normal personalized generation with a selected resume and saved job.
2. Verify the Retry action manually after a transient 429/503/504 response and
   confirm the resume and job selections remain selected.
3. Ensure any deployed reverse proxy or hosting request timeout exceeds the
   65-second frontend/backend request budget.
