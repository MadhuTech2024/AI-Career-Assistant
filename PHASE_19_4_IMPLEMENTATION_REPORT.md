# Phase 19.4 — Interview Management and Scheduling

**Status:** Implemented; stopped before Phase 19.5.  
**Database migration:** None required. Existing Phase 19.2 `Interview` and `ApplicationActivity` tables are reused.  
**Production database:** Not accessed or modified.

## 1. Existing model reuse

The implementation uses the existing [Interview](./backend/app/models/interview.py) model and its current fields:

- `id`, `user_id`, and `application_id`
- `title`, `interview_type`
- `scheduled_start`, `scheduled_end`, `timezone`
- `interviewer_name`, `interviewer_email`, `meeting_url`, `location`, `preparation_notes`
- `status`, `created_at`, and `updated_at`

The existing composite `(user_id, application_id)` foreign key prevents an interview from being attached to another user's application. [ApplicationActivity](./backend/app/models/application_activity.py) stores lifecycle events and JSON metadata. No model or migration was added.

## 2. API endpoints

All interview routes require the existing bearer-token authentication dependency. Application and interview IDs are checked against the authenticated user; cross-user and nonexistent records return `404`.

| Method and path | Behavior |
|---|---|
| `POST /api/v1/interviews/` | Schedule an interview |
| `GET /api/v1/interviews/` | List interviews; supports `status`, `interview_type`, `application_id`, `sort=asc|desc`, `limit`, and `offset` |
| `GET /api/v1/interviews/{interview_id}` | Get interview details |
| `PATCH /api/v1/interviews/{interview_id}` | Partially update details without changing its schedule or ownership |
| `POST /api/v1/interviews/{interview_id}/reschedule` | Change schedule and timezone |
| `POST /api/v1/interviews/{interview_id}/complete` | Mark completed |
| `POST /api/v1/interviews/{interview_id}/cancel` | Cancel without deleting |
| `GET /api/v1/applications/{application_id}/interviews/` | List interviews attached to an owned application |

Example create request:

```json
{
  "application_id": 42,
  "title": "Technical interview",
  "interview_type": "technical",
  "scheduled_start": "2030-03-10T09:00:00-04:00",
  "scheduled_end": "2030-03-10T10:00:00-04:00",
  "timezone": "America/New_York",
  "interviewer_name": "Alex Recruiter",
  "interviewer_email": "alex@example.com",
  "meeting_url": "https://meet.example.com/room",
  "location": "Video call",
  "preparation_notes": "Review project architecture."
}
```

The response includes the interview and its application/job summary; it does not expose `user_id`. Interview types use the model's existing lowercase values (`screening`, `assessment`, `technical`, `hr`, `managerial`, `final`, `other`). Status values remain `scheduled`, `completed`, `cancelled`, and `rescheduled`.

## 3. Validation, transactions, and lifecycle

- Creation and rescheduling require timezone-aware start/end datetimes and a valid IANA timezone. Each datetime's explicit UTC offset must match that zone at that instant; end must be later than start in absolute UTC time. PATCH edits do not change the timezone independently; schedule/timezone changes go through reschedule.
- Interview type, email, HTTP(S) meeting URL, timezone, required title, extra fields, and model-aligned field lengths are validated.
- Request-supplied ownership fields are rejected; service operations always use the authenticated user's ID.
- Schedule writes and activity events share a database transaction. SQLAlchemy failures roll back; duplicate schedule constraints return a conflict response rather than leaking database details.
- Creating records `interview_scheduled`. Rescheduling sets status to `rescheduled`, which is included in active/upcoming views, and stores both previous and new schedules plus timezone and interview ID in event metadata.
- Repeating an identical reschedule, completion, or cancellation does not add another event. Completing/cancelling preserves schedule and details. A completed or cancelled interview cannot be edited or rescheduled; attempting the opposite terminal action returns `409`.
- Editing details uses PATCH semantics; omitted fields stay unchanged and nullable details can be cleared. The associated application's status is never changed.
- Interviews are never deleted.

## 4. Timezone behavior

The API stores instants as UTC-aware datetimes and retains the selected IANA timezone separately. Responses include the stored instant and timezone; the frontend formats them in that zone.

[dateTime.js](./frontend/src/utils/dateTime.js) converts `datetime-local` wall times using the selected timezone rather than the browser's implicit timezone and submits an ISO datetime with the corresponding offset. It rejects nonexistent local times during DST spring-forward and deterministically chooses the earlier occurrence for an ambiguous fall-back time. Automated checks verified New York DST gap and fold conversion, and API tests verified create/read timezone consistency through reload and reject a mismatched datetime offset.

## 5. Frontend

- Added the authenticated `/interviews` route and sidebar link.
- [InterviewsPage.jsx](./frontend/src/pages/InterviewsPage.jsx) provides schedule, edit, reschedule, details, complete, and confirmed cancel actions; application selection; status/type/category filters; date ordering; pagination; counts; loading, empty, retry, and error states.
- The list displays company/job, type/status, local date/time, meeting link/location, and details.
- [ApplicationsPage.jsx](./frontend/src/pages/ApplicationsPage.jsx) now provides a schedule action per application and shows interview summaries.
- [interviewService.js](./frontend/src/services/interviewService.js) uses the shared Axios client.
- No frontend test script is configured in the project; the production build and direct timezone utility checks were run.

## 6. Files created and modified

**Created**

- [interviews.py schema](./backend/app/schemas/interviews.py)
- [interviews.py service](./backend/app/services/interviews.py)
- [interviews.py API endpoint](./backend/app/api/v1/endpoints/interviews.py)
- [interviewService.js](./frontend/src/services/interviewService.js)
- [dateTime.js](./frontend/src/utils/dateTime.js)
- [InterviewsPage.jsx](./frontend/src/pages/InterviewsPage.jsx)
- [test_interviews_api.py](./backend/tests/test_interviews_api.py)
- [PHASE_19_4_IMPLEMENTATION_REPORT.md](./PHASE_19_4_IMPLEMENTATION_REPORT.md)

**Modified**

- [router.py](./backend/app/api/v1/router.py)
- [applications.py](./backend/app/api/v1/endpoints/applications.py)
- [index.jsx](./frontend/src/routes/index.jsx)
- [Sidebar.jsx](./frontend/src/components/Sidebar.jsx)
- [ApplicationsPage.jsx](./frontend/src/pages/ApplicationsPage.jsx)

## 7. Verification

- Full backend regression suite, including Phases 1–19.3: **232 passed** (`python -m pytest -q`).
- Focused interview API tests: **9 passed**.
- Frontend production build: **passed** (`npm run build`).
- Frontend DST conversion checks: passed for a spring-forward nonexistent time and a fall-back ambiguous time.
- Pylance diagnostics: no diagnostics in the changed interview schemas, service, endpoint, or interview tests.
- No frontend test command is configured.
- Alembic head: `a79c4f1d2e63`.
- Alembic `current` was intentionally not queried because it would connect through the configured database URL; no production database access was allowed. No migration was generated.
- Browser smoke testing could not run because the shared local Vite page was unavailable (`127.0.0.1:5173` connection failed).

## 8. Manual verification checklist

1. Sign in and open **Interviews** from the sidebar.
2. Schedule an interview for an application owned by the signed-in user; verify the company/job summary and local timezone display.
3. Refresh the page and verify the same instant, selected timezone, and details remain.
4. Try an invalid email, an invalid meeting URL, and a DST-gap time; verify friendly validation errors.
5. Edit optional details and confirm unspecified details remain.
6. Reschedule and verify status becomes **Rescheduled** and the interview remains listed.
7. Complete and cancel separate interviews; confirm schedule/details remain and repeated actions do not create duplicate activity.
8. Use another user to confirm the interview and application-linked interview list are inaccessible.

## 9. Limitations

- There is no calendar grid, reminder system, notification delivery, or background scheduler; these are outside Phase 19.4.
- There is no full activity timeline UI; interview events are persisted through the existing activity model and can be retrieved through existing activity endpoints.
- The application tracker summary fetches at most 100 interviews for its inline summary; the full interview page provides pagination.
- Local interactive browser verification remains for a running authenticated development environment.
