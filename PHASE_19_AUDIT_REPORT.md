# Phase 19.1 — Application Tracking Audit and Implementation Plan

**Audit date:** 2026-11-08  
**Scope:** Existing application/job tracking, interview and reminder readiness, activity history, analytics, API/UI design, and migration/security considerations.  
**Status:** Audit and planning only. No application source, model, migration, frontend, or configuration files were changed for this report.

## Executive summary

The application tracker currently represents each user's saved job with a `Job` row and, in normal API flows, a corresponding `Application` row. Saving a job creates the application in `Saved`; status changes overwrite the current status. The authenticated API and ordinary UI paths scope records to the current user, and the database prevents two application rows for the same `(user_id, job_id)`.

The tracker is a status list, not yet an application lifecycle system: it has no transition history, interview records, reminder records, or application activity timeline. Job deadlines and notes are stored on `Job`; deadlines are dates displayed in the job details view and do not trigger reminders or notifications. The current schema/API has no interview or reminder scheduling mechanism.

The main implementation concerns for Phase 19 are: preserve the existing `Offered` and `Not Interested` data/API values; make archive behavior consistent across application lists, dashboard counts, and activity; distinguish a saved listing from a submitted application for analytics; and make each new child record's user ownership enforceable and testable.

## 1. Existing application-tracking architecture

### Backend

- FastAPI routers are assembled in [router.py](./backend/app/api/v1/router.py). The applications and jobs routers are separate.
- [get_current_user](./backend/app/api/deps.py) validates the bearer JWT, resolves the user from the token subject, and rejects missing, invalid, expired, or nonexistent-user credentials.
- [Application](./backend/app/models/application.py) stores a user ID, job ID, current status, `created_at`, and `updated_at`.
- [Job](./backend/app/models/job.py) stores the job listing and owner, provider metadata, personal `notes`, `application_deadline`, and `is_archived`.
- [jobs.py service](./backend/app/services/jobs.py) creates saved jobs and their application rows, lists and retrieves owned jobs, changes status, lists applications, and updates personal job metadata.
- [applications.py endpoint](./backend/app/api/v1/endpoints/applications.py) currently exposes an authenticated, status-filtered list only.
- [jobs.py endpoint](./backend/app/api/v1/endpoints/jobs.py) exposes job creation/list/detail/deletion, status updates by job ID, and resume matching.
- [dashboard.py endpoint](./backend/app/api/v1/endpoints/dashboard.py) computes dashboard metrics and recent activity directly in the endpoint; there is no separate dashboard-summary service.
- The current Alembic head is `e84c2a61f907`, [the Phase 18 migration](./backend/alembic/versions/e84c2a61f907_add_multi_source_job_discovery_fields.py). The application table was introduced in [a388717434a3](./backend/alembic/versions/a388717434a3_add_job_ownership_and_applications.py).

### Frontend

- [ApplicationsPage.jsx](./frontend/src/pages/ApplicationsPage.jsx) is the authenticated tracker page. It loads the complete application list, shows simple counts, supports client-side text/status filtering, and offers a status select for each row.
- [JobSearchPage.jsx](./frontend/src/pages/JobSearchPage.jsx) owns the job list/detail workflow, job status updates, delete, archive/restore, notes, and application deadline editing. Discovery and saved-job management share this page.
- [jobService.js](./frontend/src/services/jobService.js) is the shared service for job and application list/status requests; there is no separate application service.
- [api.js](./frontend/src/lib/api.js) attaches the JWT from browser storage and clears the session on unauthorized responses.
- [routes/index.jsx](./frontend/src/routes/index.jsx) protects `/applications` through the authenticated layout and lazy-loads the page. [Sidebar.jsx](./frontend/src/components/Sidebar.jsx) provides its navigation entry.
- [DashboardPage.jsx](./frontend/src/pages/DashboardPage.jsx) displays application counts/status distribution and recent activities returned by the dashboard API. Existing shared [StatusBadge.jsx](./frontend/src/components/StatusBadge.jsx) styles a different/older set of status names and is not the primary tracker status control.
- Existing UI notifications are transient messages, including Gmail authorization and job-action notices. There is no reminder inbox, notification feed, interview calendar, or persistent notification component.

## 2. Existing models and fields

### `Application`

| Field | Current behavior |
|---|---|
| `id` | Primary key |
| `user_id` | Non-null FK to `users.id`, indexed, cascade delete |
| `job_id` | Non-null FK to `jobs.id`, indexed, cascade delete |
| `status` | Non-null `VARCHAR(20)`, default `Saved`, database check constraint |
| `created_at` | Creation time of the tracker row |
| `updated_at` | ORM-managed last update time; not a status history |

There is a unique constraint on `(user_id, job_id)`, preventing a duplicate application row for the same owned job. The model has user/job relationships but no interview, reminder, or activity relationships.

### `Job`

In addition to listing fields, the job row owns personal tracking fields: `notes`, `application_deadline`, and `is_archived`. The personal notes/deadline are therefore attached to the saved listing, not to an independent application record. `Job.applications` is configured with delete-orphan behavior. Deleting a job deletes its application row; there is no soft-delete or historical-retention behavior.

### Existing ownership and database-integrity distinction

Normal API creation uses the authenticated user's ID for both `Job` and `Application`, and job lookup/list services check ownership. However, the two application foreign keys are independent; the database does not currently enforce that an application and its referenced job have the same owner. `list_applications` filters by `Application.user_id` and eager-loads `Application.job`, without also filtering `Job.user_id`. Ordinary application routes do not provide a way to create a mismatched pair, but the schema lacks this defense against inconsistent rows from other writers or future code.

## 3. Existing API endpoints and behavior

All routes below are under `/api/v1` and require the existing bearer authentication unless stated otherwise.

| Endpoint | Existing behavior |
|---|---|
| `POST /jobs/` | Creates a user-owned `Job` and one `Application` with status `Saved`; returns the job plus current application status. |
| `GET /jobs/` | Lists active (non-archived) saved jobs, with text/title/company/location/description filters and an optional application status filter. No pagination parameters are exposed on this endpoint. |
| `GET /jobs/{job_id}` | Returns an owned job and its current status. |
| `DELETE /jobs/{job_id}` | Hard-deletes the owned job; related application rows are deleted by cascade. |
| `PATCH /jobs/{job_id}/status` | Sets the application status for the authenticated user's job; accepts any allowed status, with no transition graph or event record. |
| `POST /jobs/{job_id}/match` | Matches an owned job against an owned resume; not part of application lifecycle management. |
| `GET /applications/` | Lists applications owned by the authenticated user; optional `?status=` filter. No pagination, search, archive filter, or application detail endpoint. |
| `GET /dashboard/summary` | Computes counts, status distribution, recent resume/application activity, and resume data. Application activity is synthesized from the current status and its `updated_at`; it does not represent a persistent event timeline. |

The response schemas in [jobs.py](./backend/app/schemas/jobs.py) include an `ApplicationResponse` with the current status and nested job summary. There is no application-specific update schema beyond status update, nor interview/reminder/activity/analytics schema.

## 4. Existing status workflow

### Current persisted and API statuses

The database model, Pydantic `ApplicationStatus`, and frontend service currently allow:

- `Saved`
- `Applied`
- `Interview`
- `Rejected`
- `Offered`
- `Not Interested`

The initial application migration allowed the first five (without `Not Interested`); Phase 18 migration expanded the database check to add `Not Interested`. `VARCHAR(20)` can store the requested `Technical Interview` value (19 characters), but the database check and Pydantic/frontend allowed-value lists must still be expanded before it can be used.

The dashboard's `APPLICATION_STATUSES` tuple currently contains `Not Interested` twice. Its dict construction collapses duplicate keys, so this is not a second persisted status, but it is redundant status-list maintenance.

### How status changes work today

The Applications page and Job Search page call `PATCH /jobs/{job_id}/status`. The service assigns the new value and commits it. The API validates membership in the allowed literal and the database check provides a second validation layer. There is no ordered transition policy: any allowed status can replace any other allowed status. Only `updated_at` changes; prior values, actors, and transition timestamps are not stored.

### Compatibility recommendation

Use the existing `Offered` as the canonical API/database value for the requested lifecycle's “Offer”; do not add a competing `Offer` status. Retain `Not Interested` for backward compatibility even though it is outside the proposed core lifecycle. Treat it as a non-active/opt-out outcome in analytics and UI. Keep `Interview` as a general interview stage and add the requested `Screening`, `Assessment`, `Technical Interview`, and `HR Interview` stages. Add `Withdrawn` as a distinct terminal status.

Proposed canonical lifecycle values:

1. `Saved`
2. `Applied`
3. `Screening`
4. `Assessment`
5. `Interview`
6. `Technical Interview`
7. `HR Interview`
8. `Offered` (the existing value corresponding to “Offer”)
9. `Rejected`
10. `Withdrawn`

`Not Interested` remains supported as an existing compatibility status. It should not be silently mapped to `Rejected` or `Withdrawn`.

### Duplicate applications and archive behavior

- The `(user_id, job_id)` unique constraint prevents duplicate application records for one job row.
- Phase 18 provider/external-ID deduplication and canonical URL reuse reduce duplicate saved listings in the discovery save path. A user can still create duplicate manual `Job` rows for the same real-world opening; those are distinct `job_id`s and can each have an application row.
- `/jobs/`, recommendations through `list_saved_jobs`, and the dashboard's saved-job count exclude archived jobs.
- `/applications/` does not exclude archived jobs. Dashboard application/status counts and synthesized status activity also include archived records. Thus archive does not currently mean “remove from active application tracking” consistently.
- `Application.created_at` is the time a job was saved, not necessarily when the user applied. Monthly application analytics cannot accurately use it as an application-submission date.

## 5. Audit findings and missing functionality

| # | Priority | Finding | Observed behavior / root cause | Expected behavior and recommended action |
|---|---|---|---|---|
| 1 | High | No persistent application status history | Status is overwritten on `Application`; `updated_at` is the only change marker. Dashboard activity is computed from the current status, so old transitions cannot be reconstructed. | Add append-only application activity events in the same transaction as each status change. Do not invent historical events for existing records. |
| 2 | High | No interview management | No interview model, schema, API, page, or calendar/list state exists. | Add user-scoped interview records referencing an owned application, CRUD and lifecycle actions, and persistent reschedule/completion/cancellation events. |
| 3 | High | No reminder system | `Job.application_deadline` is a date field only. The Job Search UI says deadlines are stored as reminders, but no reminder record or notification is created; it explicitly says no notification is sent. No scheduler is configured in application dependencies/code. | Add persisted reminders and an in-app due/upcoming/overdue view. Describe reminders as surfaced in-app only; do not claim delivery or send email. |
| 4 | High | Archive behavior is inconsistent | Active job lists/recommendations/dashboard saved-job count exclude archives, while application lists and dashboard application/status/activity data include them. | Define archive semantics once and apply consistently to application list, dashboard, analytics, recommendations, and reminders. Provide an explicit archived filter/view. |
| 5 | High | Application list has no detail or pagination contract | `GET /applications/` returns all rows, with optional status only. The page filters search client-side and has no application detail route. | Add server-side paging/search/filtering and an application detail view while preserving existing list response compatibility. |
| 6 | Medium | No transition validation or lifecycle timestamps | Any allowed status can replace any other; there is no `applied_at`, transition timestamp, or explicit reopen/correction behavior. | Define supported transitions and correction/reopen semantics. Record transitions persistently; track `applied_at` separately from the original saved-row `created_at`. |
| 7 | Medium | Analytics cannot distinguish saved jobs from submitted applications | A tracker row is created when a job is saved, and the current `created_at` predates or may differ from actual application submission. | Define each metric and use first transition to `Applied`/`applied_at`; identify legacy coverage limitations. |
| 8 | Medium | Ownership invariant is not enforced by the database | `Application.user_id` and `Application.job_id` reference separate rows; no composite owner relationship. Most service queries scope correctly, but `list_applications` trusts the application owner then returns its related job. | For new child tables, enforce application ownership in every query and consider composite `(user_id, application_id)` foreign keys backed by a matching unique key. Add regression tests for mismatched ownership. |
| 9 | Medium | Manual duplicate listings remain possible | Uniqueness is per application/job row; manual jobs with the same URL or opening can be inserted as distinct rows. | Keep one canonical application per saved job; decide whether manual job URL deduplication is desired. Avoid preventing legitimate separate openings at one company. |
| 10 | Low | Status definitions are repeated and slightly inconsistent | Status literals/check constraints are maintained in model/schema/service/frontend; dashboard tuple repeats `Not Interested`, and `StatusBadge` still styles older labels such as `Review` and `Offer`. | Centralize backend status metadata and keep client constants/tests synchronized; update shared status styling during the approved implementation. |
| 11 | Low | No interview/reminder/activity test coverage | Existing job tests cover authenticated CRUD, owner isolation, status changes, and job/resume matching. There are no interview, reminder, reschedule, completion, overdue, or activity-history tests because those features do not exist. Frontend package scripts provide a production build but no test runner. | Add backend endpoint/service tests and frontend component/interaction tests as part of implementation; verify mobile layouts and timezone edge cases. |

## 6. Proposed database design

Do not modify the existing `Job`/`Application` architecture into duplicate application models. Extend `Application` for lifecycle fields and add only the three required domain models.

### Application extension

- Extend the existing status check and API/frontend literals with `Screening`, `Assessment`, `Technical Interview`, `HR Interview`, and `Withdrawn`; preserve `Offered` and `Not Interested`.
- Add `applied_at` (nullable, timezone-aware UTC) to identify when a record first becomes `Applied`. Preserve the original value during later stage transitions unless a user explicitly corrects it.
- Consider `closed_at` for terminal outcomes, defined and maintained consistently for `Offered`, `Rejected`, and `Withdrawn`; do not infer legacy close dates from `updated_at`.
- Keep existing job notes/deadlines readable for backward compatibility. Decide whether application-specific notes belong on `Application`; avoid silently moving or duplicating existing `Job.notes`.

### Interview

Proposed `interviews` fields:

- `id`, `application_id`, `user_id`
- `title`, `interview_type`
- `starts_at`, `ends_at` as timezone-aware instants stored in UTC
- `timezone` as an IANA zone name (for example `Asia/Kolkata`)
- `interviewer_name`, nullable `interviewer_email`
- nullable `meeting_url`, nullable `location`
- nullable `preparation_notes`
- `status` with at least `scheduled`, `completed`, and `cancelled`
- `created_at`, `updated_at`

Company and role should be derived from the associated application's job rather than copied as mutable duplicate fields. Rescheduling should update the interview's scheduled time, leave its lifecycle status as `scheduled`, and append an `interview_rescheduled` activity event with prior/new times. A canceled or completed interview should not appear as upcoming.

### Reminder

Proposed `reminders` fields:

- `id`, required `application_id`, `user_id`
- `title`, nullable `description`
- `reminder_type`: recruiter follow-up, application follow-up, interview preparation, interview reminder, application deadline, or custom
- `due_at` as a timezone-aware UTC instant and `timezone` as an IANA zone name
- lifecycle `status` (`pending`, `completed`, `cancelled`), nullable `completed_at`
- `created_at`, `updated_at`

Snooze/reschedule updates `due_at` and writes a rescheduled event. Repeated reminders should be allowed; do not add a uniqueness constraint that prevents intentional multiple follow-ups. If scheduled reminders are later delivered externally, add an idempotency/delivery record rather than overloading the completion flag.

### Application activity event

Proposed append-only `application_activity_events` fields:

- `id`, `application_id`, `user_id`
- constrained `event_type`
- human-readable `description`
- `occurred_at` (UTC, server-generated)
- nullable JSON metadata for structured before/after status or schedule details

Create events in the same database transaction as the application/interview/reminder change they describe. Do not backfill fabricated history. Existing applications should start receiving history only from the feature rollout forward.

### Relationships, indexes, constraints, and deletion

- All three tables should reference `Application`; use `ON DELETE CASCADE` if retaining current hard-delete semantics. Deleting a job currently deletes its application and should therefore remove its interviews, reminders, and events. Prefer archive over deletion for normal UX and warn before destructive deletion.
- Include `user_id` on child records for efficient owner-scoped queries and indexes. For stronger database enforcement, add a unique `(user_id, id)` key on `applications` and composite child FK `(user_id, application_id)` to it; this prevents a child row from claiming a different owner than its application.
- Useful indexes: interviews `(user_id, status, starts_at)`, reminders `(user_id, status, due_at)`, activity `(user_id, application_id, occurred_at, id)`. Add an application status/owner index only if query plans show it is needed.
- No unique interview/reminder business key is apparent. Validate time ranges (`ends_at > starts_at`), valid statuses/types, bounded text/URL lengths, and timezone names at the API/service layer.
- Use timezone-aware datetimes at API boundaries and PostgreSQL `TIMESTAMP WITH TIME ZONE` for instants. Preserve the IANA timezone separately so the frontend can display local wall time and apply daylight-saving rules. Reject naive/ambiguous inputs or require an explicit offset plus timezone.

## 7. Proposed API design

Retain existing routes and response shapes where possible; add capabilities to the existing applications resource rather than creating duplicate application services.

### Application pipeline

- `GET /api/v1/applications/`: extend with pagination, search, status, archive inclusion, and stable ordering. Preserve current defaults and fields.
- `GET /api/v1/applications/{application_id}`: owned application detail, nested job, lifecycle timestamps, and summary counts/links.
- `PATCH /api/v1/applications/{application_id}`: update supported application-specific details/status with validation and event recording.
- Keep `PATCH /api/v1/jobs/{job_id}/status` as a backward-compatible adapter to the application status service; new UI may use the application ID route.
- `GET /api/v1/applications/{application_id}/activity`: authenticated, paginated chronological event history.

### Interviews

- `POST /api/v1/applications/{application_id}/interviews`
- `GET /api/v1/interviews?window=upcoming|completed|all&status=...`
- `GET /api/v1/interviews/{interview_id}`
- `PATCH /api/v1/interviews/{interview_id}`
- `POST /api/v1/interviews/{interview_id}/reschedule`
- `POST /api/v1/interviews/{interview_id}/cancel`
- `POST /api/v1/interviews/{interview_id}/complete`
- `DELETE /api/v1/interviews/{interview_id}`

The nested creation route verifies the application belongs to the authenticated user. All item routes must scope by both child owner and application owner.

### Reminders

- `POST /api/v1/applications/{application_id}/reminders`
- `GET /api/v1/reminders?state=upcoming|overdue|completed|all&type=...`
- `GET /api/v1/reminders/{reminder_id}`
- `PATCH /api/v1/reminders/{reminder_id}`
- `POST /api/v1/reminders/{reminder_id}/complete`
- `POST /api/v1/reminders/{reminder_id}/snooze` with a validated new due time
- `DELETE /api/v1/reminders/{reminder_id}`

Overdue and upcoming are query classifications of pending reminders, not proof that a notification was delivered.

### Analytics

- `GET /api/v1/applications/analytics/summary`
- `GET /api/v1/applications/analytics/monthly?months=...&timezone=...`

Every query derives user identity from the JWT, never a request-supplied user ID.

## 8. Proposed analytics definitions

Use a documented reporting timezone; until a user timezone preference exists, require a valid timezone query parameter or use UTC and label it clearly. Apply one archive rule to all active metrics.

| Metric | Proposed calculation |
|---|---|
| Total applications | Non-archived records with status other than `Saved` and `Not Interested`; withdrawn applications may be shown separately and excluded from active totals. |
| Applications by status | Counts of non-archived records by current status, including `Saved` and retained `Not Interested`; show archived records only in an explicit archived view. |
| Applications by month | Count of applications by `applied_at` in the reporting timezone, not by saved-row `created_at`. Legacy rows without `applied_at` are not silently assigned an application date. |
| Upcoming interviews | `scheduled` interviews with `starts_at >= now` and a non-archived, non-withdrawn application. |
| Completed interviews | Interviews with `status=completed`; optionally show archived application results in a separate archived view. |
| Pending follow-ups | Pending recruiter/application follow-up reminders attached to active, non-withdrawn applications. |
| Overdue reminders | Pending reminders with `due_at < now`; cancelled/completed reminders are excluded. |
| Interview conversion rate | Distinct submitted applications with at least one recorded interview or interview-stage event divided by submitted active applications. Only post-rollout event coverage is authoritative. |
| Offer conversion rate | Distinct submitted active applications with current `Offered` status divided by submitted active applications. |
| Rejection rate | Distinct submitted active applications with current `Rejected` status divided by submitted active applications. |

All rates return `0` (and optionally an explicit zero denominator) when the denominator is zero. Saved, `Not Interested`, withdrawn, and archived records are excluded from submitted-active denominators. Definitions should be finalized before implementation; in particular, event-backed conversion data will be incomplete for pre-Phase-19 applications.

## 9. Proposed frontend architecture

- Extend the existing Applications page; keep its shared shell, colors, typography, and protected route.
- Add **Board** and **List** modes over the same paginated application query. Board columns use the canonical statuses; accessible select/actions remain available for keyboard and mobile users.
- Add an application detail drawer or nested route showing job details, current status, applied date, notes, interviews, reminders, and chronological activity. Use the existing job page where applicable rather than duplicating job listing content.
- Add interview list/upcoming/completed views and a focused create/edit/reschedule form. A full calendar grid can follow the simpler, reliable list view.
- Add reminder views for upcoming, overdue, completed, and canceled reminders; support complete and snooze actions with explicit feedback.
- Add summary cards and monthly/status charts. No chart library is currently in the frontend dependencies; begin with accessible SVG/CSS bars or explicitly approve a chart dependency rather than assuming one exists.
- Add responsive behavior for narrow screens: horizontally scrollable or stacked board columns, touch-sized status/actions, and no forced wide table.
- Use explicit loading, empty, retry/error, optimistic-update rollback, and timezone-formatted states. Do not label an in-app reminder as delivered unless shown to the user by an actual mechanism.
- Extend the dashboard with upcoming interviews and due/overdue reminder summaries only after the backend endpoints are available; avoid duplicate fetching by reusing the dashboard summary response or cached shared services.

## 10. Reminder execution strategy

The inspected backend application code and declared requirements contain no APScheduler, Celery, cron task, or reminder delivery worker. The current README describes Render deployment and notes that free instances may sleep; an in-process timer would be unreliable across sleeping instances, restarts, and multiple workers.

**Phase 19 recommendation: reliable in-app reminders without a background scheduler.**

1. Persist reminders in PostgreSQL.
2. On dashboard/reminder-page load, query pending reminders by user and due time to return upcoming and overdue items.
3. Refresh while the user is active (manual refresh or bounded polling) if near-real-time UI updates are needed.
4. Mark completion only on explicit user action.
5. State clearly that no push/email notification has been sent.

This makes reminder state durable and accurately queryable without claiming delivery. If later requirements include delivery while the user is offline, add a separately deployed worker and transactional outbox with leases/retries/idempotency; do not run a process-local scheduler in each API worker. Gmail remains draft-only and must not be used to send reminders without a separately approved feature.

## 11. Security and reliability considerations

- Continue to obtain `user_id` only from `get_current_user`; ignore/reject user IDs supplied by clients.
- Scope every application/interview/reminder/event read and mutation to the current user. For child resources, verify the related application is also owned.
- Add tests for User A attempting to read, update, complete, reschedule, snooze, or delete User B's records.
- Validate interview end-after-start, timezone names, aware timestamps, meeting URL scheme/length, interviewer email, bounded notes, reminder due time, and status/type enums at the Pydantic boundary.
- Store UTC instants and timezone identifiers; do not infer a timezone from browser locale without sending it explicitly.
- Commit application updates and their activity event together. Interview/reminder reschedules and their event must also be atomic. Roll back on failure; avoid a successful response with a missing event.
- Prefer append-only event rows and don't expose/edit arbitrary event metadata from the client.
- Consider optimistic concurrency (`updated_at`/version) for simultaneous status updates and reschedules; ensure repeated complete/snooze actions are idempotent or return a clear conflict.
- Use database indexes for owner/state/due-time queries; avoid a per-user N+1 query for detail activity.
- Do not log interviewer email, meeting URLs, notes, or reminder descriptions unnecessarily.
- Use archive as a reversible workflow action; hard deletion should be explicit and explain that associated schedules/history are removed if cascading.

## 12. Migration requirements and backward compatibility

No migration was created in this audit. Phase 19 migrations should follow `e84c2a61f907` and be tested against disposable PostgreSQL-compatible and SQLite test databases as appropriate; production Neon must not be used for destructive validation.

Expected schema work:

1. Expand the application status check constraint to allow new statuses while preserving all current values, including `Not Interested`; keep `Offered` canonical. `VARCHAR(20)` already fits `Technical Interview`.
2. Add nullable application lifecycle timestamps (at minimum `applied_at`); do not backfill historical application dates from job-save timestamps.
3. Create interviews, reminders, and application activity tables with timezone-aware timestamps, owner/application FKs, suitable indexes, and lifecycle/type checks.
4. Add any composite ownership key/FKs with an explicit data-integrity check before enforcement.
5. Preserve old API paths and status values. If archive semantics change, add explicit archived filtering rather than silently deleting or migrating archived records.
6. Downgrade policy must explicitly address new statuses and data in newly created tables. Avoid destructive downgrade behavior that silently discards user-created interviews/reminders/history; document backup/export requirements.

## 13. Ordered implementation plan for Phase 19.2–19.9

### Phase 19.2 — Finalize lifecycle semantics and contracts
- Confirm canonical status names (`Offered` retained), `Not Interested` treatment, transition/correction/reopen rules, archive semantics, analytics denominators, and reporting timezone.
- Define Pydantic request/response types and endpoint compatibility behavior before modifying schema.
- Write the status transition and legacy-data test matrix.

### Phase 19.3 — Application lifecycle persistence
- Add `applied_at` and any agreed application-specific details.
- Expand database/API/frontend status support without rewriting old values.
- Add an append-only activity-event model and transactional event recording for creation/status changes.
- Keep the legacy job-ID status endpoint as a compatibility adapter.

### Phase 19.4 — Application API and archive consistency
- Add paginated/searchable application list and application detail/update endpoints.
- Apply owner and archive filters consistently.
- Add tests covering legacy routes, archived rows, duplicates, ownership, and transition behavior.

### Phase 19.5 — Interview management
- Add interview model/schema/service and user-scoped create/list/detail/update/reschedule/cancel/complete/delete endpoints.
- Validate UTC instants, IANA timezone, schedule ranges, and atomic activity events.
- Add backend tests for timezone edge cases, status changes, ownership, cascades, and concurrent/repeated actions.

### Phase 19.6 — Persistent in-app reminders
- Add reminder persistence and user-scoped upcoming/overdue/completed listing and actions.
- Implement complete and snooze/reschedule with durable activity events.
- Integrate reminders into the dashboard and tracker; make no delivery claims and send no emails.

### Phase 19.7 — Activity timeline and analytics APIs
- Add paginated chronological application activity.
- Implement summary and monthly aggregates using documented formulas, timezone, archive, and legacy-event rules.
- Add zero-denominator and cross-user isolation tests; validate query plans and indexes.

### Phase 19.8 — Frontend application workspace
- Add board/list controls, application detail, interview and reminder forms/views, timeline, analytics, loading/error/empty states, and mobile layouts.
- Keep existing job discovery and saved-job workflows intact; use existing API client and design patterns.
- Add focused component/interaction tests and responsive verification.

### Phase 19.9 — End-to-end verification and deployment readiness
- Run full backend suite, frontend tests/build, migration upgrade/downgrade checks, and owner-isolation tests.
- Manually verify application creation/status history, interview scheduling/rescheduling/cancellation/completion, reminder completion/snooze/overdue states, archive behavior, analytics, and mobile layout.
- Document migration rollout, rollback/data-retention policy, reminder delivery limitations, and deployment requirements. Do not configure production notifications or Gmail sending.

## 14. Risks and backward-compatibility concerns

1. **Status migration:** Existing clients and database rows use `Offered` and `Not Interested`; adding a parallel `Offer` risks duplicated counters and broken filters.
2. **Saved versus applied:** Job save creates an application row immediately. Analytics or UI that calls every row a submitted application will inflate application counts unless `Saved` is handled separately.
3. **Archive inconsistency:** Changing list/dashboard defaults may alter existing counts. Define active and archived views before changing API behavior.
4. **No backfilled history:** Prior statuses, interview schedules, and reminder dates cannot be reliably reconstructed. New analytics must disclose the start of reliable event coverage.
5. **Current deadline field:** `Job.application_deadline` is a date-like job attribute and not a reminder. Migrating it into reminders risks losing the original listing deadline or creating duplicate reminders; preserve it and create reminders only by explicit, documented migration/user action.
6. **Hard deletion:** Existing job deletion cascades to its application. New child tables will also be lost if the same cascade is retained; archive should be the normal non-destructive alternative.
7. **Timezone/DST:** A local date/time without an explicit zone/offset can be ambiguous during DST transitions. Require a timezone-aware request contract and test DST boundaries.
8. **Deployment reliability:** A process-local scheduler is unsafe for sleeping/multiple API instances. In-app query-based reminders are durable; external delivery requires a separate worker/outbox design.
9. **Database ownership:** Existing simple FKs do not encode the job/application owner equality invariant. New child relations should not repeat that gap.
10. **Frontend test tooling:** The frontend currently has Vite build scripts but no configured test runner; test strategy and any dependency addition should be decided explicitly.

## Verification performed

- Inspected application/job models, schemas, API endpoints, services, dashboard aggregation, auth dependency, routes, Phase 18/current Alembic migrations, tracker/job-search/dashboard UI, shared API client/navigation/status component, requirements, and existing job tests.
- Confirmed `e84c2a61f907` is the current Alembic head.
- Searched backend application code, frontend source, and declared requirements for interview/reminder scheduling or a background scheduler; none is configured.
- No full test suite or frontend build was run for this audit-only report. Existing `test_jobs.py` coverage was inspected; it includes authenticated CRUD/owner-scope and status-update tests but no interview/reminder/activity-history coverage.
