# Gemini Cover-Letter Retry Investigation

## Findings

The existing FastAPI handler at
`backend/app/api/v1/endpoints/cover_letters.py` handles
`POST /api/v1/cover-letters/generate`. It authenticates the user, loads the
requested owned resume and saved job, extracts resume text, and synchronously
calls `generate_cover_letter`. A `GeminiAnalysisError` is translated directly
to an HTTP error using its status code. The frontend Axios request timeout is
65 seconds.

The cover-letter service makes at most two application-level provider calls.
Each caught provider error was logged by the error-mapping helper. Therefore,
the two identical lines:

```text
Gemini cover-letter generation failed: provider_timeout (status_code=504)
```

represent two failed application attempts, not duplicate logging of one
exception. The first 504 led to the one permitted retry; the second 504 ended
the operation and propagated as HTTP 504. The added mocked tests verify this
with exactly two SDK method calls for “504 then 504” and “504 then success”;
permanent errors are verified to make one call.

The 504 is an upstream/provider HTTP response, not an `httpx` local timeout:
the Google SDK raises an API error with HTTP status 504. A local timeout is a
separate `httpx.TimeoutException` path. Previously both were grouped under the
`provider_timeout` log category, so the existing logs alone could not show the
origin distinctly. The new logs identify provider 504s as `timeout_origin:
provider` and local client timeouts as `timeout_origin: local_client`. The
user-facing HTTP status remains 504 in either timeout case.

## SDK and model configuration

- Installed SDK: `google-genai` **1.75.0**.
- Effective model setting observed without reading credentials:
  `gemini-3.8-flash`.
- That same `gemini_model` setting is used by resume analysis, job matching,
  the career-agent planner, and cover-letter generation. The application
  default and `.env.example` use the same model. No evidence supports changing
  it. Its availability to the configured provider project cannot be confirmed
  without a live provider request, which was intentionally not made.
- The cover-letter client receives
  `HttpOptions(timeout=30000, retry_options=HttpRetryOptions(attempts=1))`.
  The SDK defines `HttpOptions.timeout` in milliseconds and converts it to
  seconds when configuring the HTTP request. Source inspection confirms
  `HttpRetryOptions.attempts` is the maximum total request count, including the
  original request; `attempts=1` disables SDK-level retries. The one retry is
  performed by the application loop.

## Attempt timing and frontend budget

The supplied historical log lines contain no elapsed times or timestamps, so
the actual duration of either previous attempt cannot be reconstructed. The
service now records an `elapsed_ms` value for each attempt completion and a
`total_elapsed_ms` value for the final failure. Attempt start/completion events
include attempt numbers, maximum attempts, provider HTTP status, safe failure
classification, retry decision, retry delay, timeout origin, and configured
timeout. Logs do not include prompts, resume/job contents, personal data, or
credentials.

At the configured ceiling, two provider requests can consume up to 60 seconds,
plus a retry delay of at most 2 seconds: a nominal 62-second provider/retry
budget. The frontend's 65-second Axios timeout exceeds that nominal budget by
3 seconds. This is compatible for the provider/retry portion but leaves a
narrow margin for resume extraction, network overhead, and response handling;
the deployed proxy/server timeout was not available for verification. No
timeout or retry count was increased.

## Files changed

- `backend/app/services/gemini.py` — added structured attempt start/completion
  logging, elapsed timing, retry decision and final classification fields;
  distinguishes provider HTTP 504 from local client timeout.
- `backend/tests/test_cover_letters.py` — verifies retry call counts, permanent
  error behavior, provider/local timeout distinctions, and structured attempt
  log fields.
- `GEMINI_COVER_LETTER_RETRY_INVESTIGATION.md` — this report.

The existing frontend 65-second Axios timeout and the Gemini model configuration
were inspected and left unchanged.

## Test results

- Focused cover-letter backend tests: **26 passed**.
- Full backend test suite: **258 passed**.
- Full frontend test suite: **15 passed across 6 files**.
- Frontend production build: **passed**.
- Python compile check for backend application and tests: **passed**.
- No live Gemini calls were made.

## Remaining limitations

- The previous log excerpt does not contain attempt duration data. New
  `elapsed_ms` / `total_elapsed_ms` fields will provide it for subsequent
  failures.
- A model's current availability or quota for the provider project cannot be
  validated offline.
- The hosting platform's outer request timeout is unknown. Ensure it exceeds
  the 65-second frontend request budget; the Axios setting alone cannot
  override a shorter proxy or server timeout.
