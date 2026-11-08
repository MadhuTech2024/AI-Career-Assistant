# Phase 19.3 — Application Status History and Activity

**Status:** Complete; stopped before Phase 19.4.  
**Database migration:** `a79c4f1d2e63`, based on `f31a9d8c2b47`.  
**Production database:** Not accessed or migrated.

## 1. Existing behavior addressed

- Applications were created with `Saved`, but creation and subsequent status changes did not write application activity or status history.
- Both the job status endpoint and the saved-job metadata endpoint changed the current status. Status updates through either path now use the same history and activity logic.
- The application list and dashboard status totals included archived jobs, while saved-job views treated them as archived.
- The dashboard status list contained a duplicate legacy status and did not report the added interview stages.

## 2. Implementation

### Status and submission dates

- Added one shared status enum in [application_status.py](./backend/app/core/application_status.py). It retains the existing wire values `Offered` and `Not Interested` and adds `Screening`, `Assessment`, `Technical Interview`, `HR Interview`, and `Withdrawn`. The requested user-facing “Offer” stage continues to use the established `Offered` API/database value so existing clients and stored rows remain compatible.
- Existing job creation still defaults to `Saved`. Job and discovered-job creation can optionally start at another supported status; starting as `Applied` records `applied_at` immediately.
- A transition to `Applied` sets `applied_at` only if it is still null. Leaving and later returning to `Applied` does not replace the first timestamp. Existing applications are not backfilled.
- `applied_at` is included in application list responses.
- Repeating the current status is a no-op; it does not create duplicate history or activity records.
- Each actual transition writes one status-history row and a `status_changed` activity row in the same transaction. Offer, rejection, and withdrawal transitions also write their corresponding special activity event.
- Job creation writes an `application_created` activity event. It does not create an initial status-history row because no status transition has occurred.

### API and ownership

- Preserved `PATCH /api/v1/jobs/{job_id}/status`; it now accepts optional status notes and records history/activity.
- Saved-job metadata updates through `PATCH /api/v1/job-discovery/saved/{job_id}` use the same transition logic.
- Example status update: `PATCH /api/v1/jobs/42/status` with `{"status":"Applied","notes":"Submitted online"}`. The response remains the existing job response with `"application_status":"Applied"`.
- History reads return `{ "history": [{ "previous_status": "Saved", "new_status": "Applied", "notes": "Submitted online", ... }], "total": 1 }`; activity reads return `{ "activities": [{ "event_type": "status_changed", ... }], "total": 1 }`.
- Added authenticated, owner-scoped reads:
  - `GET /api/v1/applications/{application_id}/status-history`
  - `GET /api/v1/applications/{application_id}/activity`
- Both reads verify application and job ownership and return `404` for another user's application.

### Archive behavior and frontend

- `GET /api/v1/applications/` and dashboard application counts/status distributions now include active jobs only.
- Dashboard `interview_count` includes `Interview`, `Technical Interview`, and `HR Interview`.
- Archiving does not delete status history or activity; owner-scoped history/activity reads remain available. Restoring a job returns it to the active application list with its original `applied_at`.
- Updated the shared frontend status options and dashboard breakdown to include the supported lifecycle values. The tracker interview statistic now aggregates the interview stages.

## 3. Database changes

- Added [a79c4f1d2e63_expand_application_pipeline_statuses.py](./backend/alembic/versions/a79c4f1d2e63_expand_application_pipeline_statuses.py) to expand the `applications.status` check constraint.
- The downgrade refuses to run while applications use newly added lifecycle values. It does not rewrite or discard those statuses.
- No production database was accessed. The migration head is `a79c4f1d2e63`.
- No new tables or other database fields were added in this phase.

## 4. Files created

- [application_status.py](./backend/app/core/application_status.py)
- [a79c4f1d2e63_expand_application_pipeline_statuses.py](./backend/alembic/versions/a79c4f1d2e63_expand_application_pipeline_statuses.py)
- [PHASE_19_3_IMPLEMENTATION_REPORT.md](./PHASE_19_3_IMPLEMENTATION_REPORT.md)

## 5. Files modified

- Backend: [application.py](./backend/app/models/application.py), [application_status_history.py](./backend/app/models/application_status_history.py), [jobs.py](./backend/app/services/jobs.py), [applications.py](./backend/app/api/v1/endpoints/applications.py), [jobs.py](./backend/app/api/v1/endpoints/jobs.py), [dashboard.py](./backend/app/api/v1/endpoints/dashboard.py), [jobs.py](./backend/app/schemas/jobs.py), [job_discovery.py](./backend/app/schemas/job_discovery.py), [dashboard.py](./backend/app/schemas/dashboard.py).
- Frontend: [jobService.js](./frontend/src/services/jobService.js), [ApplicationsPage.jsx](./frontend/src/pages/ApplicationsPage.jsx), [DashboardPage.jsx](./frontend/src/pages/DashboardPage.jsx).
- Tests: [test_jobs.py](./backend/tests/test_jobs.py), [test_dashboard.py](./backend/tests/test_dashboard.py), [test_job_discovery_api.py](./backend/tests/test_job_discovery_api.py), [test_application_lifecycle_models.py](./backend/tests/test_application_lifecycle_models.py).

## 6. Verification

- Complete backend suite: **221 passed** on the initial final run (`python -m pytest -q`). Additional rollback, all-status, and archived-update regression cases were added afterward; rerun results are recorded below after final validation.
- Focused application, dashboard, and discovery API tests: **21 passed** on the initial focused run; additional regression cases were added afterward.
- Added migration coverage on a disposable SQLite schema for upgrade, downgrade, preservation of legacy statuses, and the downgrade guard.
- Alembic offline PostgreSQL SQL generation: passed.
- Alembic head: `a79c4f1d2e63`.
- Frontend production build: passed (`npm run build`).
- Pylance reported no diagnostics in the changed backend application modules. Test-only warnings are unused parameters in existing mock helpers, plus the new rollback mock's unused session argument.

## 7. Remaining scope and limitations

- Existing applications have no fabricated history or activity. Their `applied_at` remains null unless an actual future transition sets it.
- The activity and status-history endpoints are available, but a timeline/history panel is not yet surfaced in the frontend.
- Application statuses are validated against the shared allowed values; transitions are not constrained by a separate state-transition graph.
- Interviews, reminders, scheduling/delivery, analytics, and a Kanban/pipeline redesign are not implemented in this phase.
- Deployment requires reviewing and applying the migration in the target environment; no live PostgreSQL or Neon migration was performed.
