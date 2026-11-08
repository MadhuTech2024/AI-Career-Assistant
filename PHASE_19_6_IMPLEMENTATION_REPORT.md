# Phase 19.6 — Complete Application Activity Timeline

**Status:** Implemented; focused verification passed.  
**Storage:** Reuses `ApplicationActivity`; no second activity table or event backfill.  
**Production database:** Not accessed or modified.

## Timeline API

Extended the existing authenticated `GET /api/v1/applications/{application_id}/activity` route, preserving its `activities` and `total` fields and adding pagination/timeline details:

- `limit` (1–100, default 50) and `offset` (default 0).
- `event_type` filter using the known application activity event values.
- `since` inclusive and `until` exclusive timezone-aware datetime filters.
- Newest-first order with `id` descending as deterministic tie-breaker.
- Response includes `title`, `timestamp`, `created_at`, description, event metadata, related application/job summary, and related interview/reminder IDs where present.

The route returns `404` for another user's or nonexistent application. Both count and page queries include authenticated `user_id` and application ID. Archived applications retain timeline events. Reads do not mutate history. No client-facing update/delete endpoint was added, preserving append-only behavior at the API/service layer.

## Events

Timeline titles and data are provided for application creation/status, offers, rejection, withdrawal, archive/restore, note updates, interview scheduled/rescheduled/completed/cancelled, and reminder created/updated/rescheduled/completed/cancelled events. Event-specific identifiers and structured metadata are exposed without `user_id` or raw database objects.

Archive/restore and non-empty note updates are recorded atomically with the existing job metadata update. Interview and application-linked reminder events continue to be recorded in their lifecycle transactions. Existing rows are not backfilled; the timeline shows only events that were actually recorded.

## Files created and modified

**Created**

- [activity.py schema](./backend/app/schemas/activity.py)
- [test_activity_timeline_api.py](./backend/tests/test_activity_timeline_api.py)
- [PHASE_19_6_IMPLEMENTATION_REPORT.md](./PHASE_19_6_IMPLEMENTATION_REPORT.md)

**Modified**

- [applications.py endpoint](./backend/app/api/v1/endpoints/applications.py)
- [jobs.py service](./backend/app/services/jobs.py)
- [test_jobs.py](./backend/tests/test_jobs.py) to assert newest-first activity order and archive/restore events
- [test_reminders_api.py](./backend/tests/test_reminders_api.py) to verify snooze/restore metadata independent of event ordering

## Verification

- Activity timeline, reminders, interviews, and job/application regressions: **33 passed**.
- Coverage includes authentication/ownership, unknown application, date and event filters, pagination, deterministic ordering, archived/restored history, related application/interview/reminder identifiers, and read-only timeline behavior.
- No migration was needed in this phase; event-type changes were already introduced and verified in Phase 19.5.
- Pylance diagnostics: no diagnostics in the activity schema, endpoint, or application service.
- No live database or browser was accessed for this phase.

## Limitations

- Historical activity is intentionally incomplete before each workflow began recording events.
- General reminders without an application ID cannot appear in an application timeline; they remain visible through the reminder API.
- The UI integration is performed in Phase 19.8.
