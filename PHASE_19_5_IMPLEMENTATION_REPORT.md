# Phase 19.5 — Reminder Management and Follow-up

**Status:** Implemented and focused verification passed.  
**Model:** Reused the existing Phase 19.2 `Reminder`; no duplicate model or field was added.  
**Migration:** `d2a14f7b8c30_extend_activity_event_types` (adds `reminder_cancelled`, `reminder_updated`, `application_archived`, and `application_restored`).  
**Production database:** Not accessed or modified.

## Reminder lifecycle and storage

The existing model already provided user/application IDs, title and description, reminder type, timezone-aware `remind_at`, IANA timezone, `pending`/`completed`/`cancelled` status, completion timestamp, snoozed-until timestamp, and created/updated timestamps. It supports both application-linked and general user-owned reminders.

- Upcoming: pending with actionable time later than now.
- Due: pending with actionable time equal to now.
- Overdue: pending with actionable time earlier than now.
- Actionable time is `snoozed_until` when set; otherwise it is `remind_at`. A future snooze is also classified as snoozed.
- Completed and cancelled items are excluded from upcoming, due, and overdue queries.
- Completion/cancellation preserve the reminder row. `DELETE /reminders/{id}` is a compatibility action that cancels, not a hard delete.
- Repeating completion, cancellation, identical snooze, and unchanged PATCH operations do not write duplicate activity events.

Dates must be timezone-aware. The explicit UTC offset is validated against the submitted IANA timezone; timestamps are normalized to UTC for storage and the zone is retained for presentation. Snoozing uses the reminder's selected zone. A snoozed reminder can be restored to its original `remind_at`.

## Authenticated APIs

| Method and path | Behavior |
|---|---|
| `POST /api/v1/reminders/` | Create an application-linked or general reminder |
| `GET /api/v1/reminders/` | Filter by state, type, application; paginate and sort |
| `GET /api/v1/reminders/{id}` | Get an owned reminder |
| `PATCH /api/v1/reminders/{id}` | Partially update details; schedule and timezone change together |
| `POST /api/v1/reminders/{id}/complete` | Complete explicitly |
| `POST /api/v1/reminders/{id}/snooze` | Snooze until a future timezone-aware instant |
| `POST /api/v1/reminders/{id}/restore` | Clear snooze and restore original due time |
| `POST /api/v1/reminders/{id}/cancel` | Cancel without deleting |
| `DELETE /api/v1/reminders/{id}` | Cancel while preserving history |
| `GET /api/v1/reminders/upcoming` | List active upcoming reminders |
| `GET /api/v1/reminders/overdue` | List active overdue reminders |
| `GET /api/v1/reminders/notifications` | Return the authenticated user's due/overdue in-app feed |
| `GET /api/v1/applications/{id}/reminders/` | List reminders for an owned application |

Limits, types, status filters, date values, extra fields, and user IDs are validated. Every read/action scopes by authenticated `user_id`; application-linked creation/listing also checks application and job ownership. Another user's record returns `404`.

## Activity and notification behavior

For application-linked reminders, creation, schedule changes/snoozes/restores, completion, cancellation, and detail edits append `ApplicationActivity` records in the same transaction. Events include the reminder ID; schedule-change metadata records previous and new schedule/timezone. General reminders have no application activity because the existing activity table requires an application ID.

There is **no background worker or external delivery**. The notification feed is a deterministic database query with a stable `reminder-{id}` identifier; refreshing it does not create duplicate records. The API explicitly returns `delivered: false`. Read/unread state is not supported by the existing model, so notifications are not represented as delivered or read. The feed updates when requested while the application is available; offline/push/email delivery is not guaranteed. No email is sent.

## Files created and modified

**Created**

- [reminders.py schema](./backend/app/schemas/reminders.py)
- [reminders.py service](./backend/app/services/reminders.py)
- [reminders.py endpoint](./backend/app/api/v1/endpoints/reminders.py)
- [d2a14f7b8c30 migration](./backend/alembic/versions/d2a14f7b8c30_extend_activity_event_types.py)
- [test_reminders_api.py](./backend/tests/test_reminders_api.py)
- [test_phase19_event_type_migration.py](./backend/tests/test_phase19_event_type_migration.py)
- [PHASE_19_5_IMPLEMENTATION_REPORT.md](./PHASE_19_5_IMPLEMENTATION_REPORT.md)

**Modified**

- [application_activity.py model](./backend/app/models/application_activity.py)
- [router.py](./backend/app/api/v1/router.py)
- [applications.py endpoint](./backend/app/api/v1/endpoints/applications.py)
- [jobs.py service](./backend/app/services/jobs.py) to record archive/restore and note events
- [test_jobs.py](./backend/tests/test_jobs.py) to assert the newly recorded archive lifecycle events

## Verification

- Reminder, migration, interview, application/job, and lifecycle-model regression selection: **46 passed**.
- Reminder API tests: **8 passed**.
- SQLite migration upgrade/downgrade and downgrade safety test: passed.
- Alembic head: `d2a14f7b8c30`.
- Alembic offline SQL generation through head: passed.
- Pylance diagnostics: no diagnostics in the new reminder schemas, service, endpoint, migration, and targeted test files.
- No production database/current revision check was made. No frontend was changed in this phase.

## Limitations

- Notifications are an in-app due-items feed, not a background delivery service. No scheduler, push, email, or read-state persistence was introduced.
- A general reminder cannot appear in an application-specific activity timeline because it is not associated with an application.
- Migration deployment still requires review and execution in the intended non-production/production environment by the project owner.
