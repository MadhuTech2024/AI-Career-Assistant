# Phase 19.2 — Database Models and Migration

**Status:** Complete; stopped before Phase 19.3.  
**Migration revision:** `f31a9d8c2b47`, based on `e84c2a61f907`.  
**Production database:** Not accessed or migrated.

## 1. Models created

- [ApplicationStatusHistory](./backend/app/models/application_status_history.py) records previous/new statuses, a nullable initial `previous_status`, timestamp, and optional notes. The status check supports existing values plus the Phase 19 lifecycle values. A check disallows a non-initial no-op transition.
- [Interview](./backend/app/models/interview.py) stores a user/application reference, title/type, timezone-aware schedule, timezone, interviewer/contact/location/meeting details, preparation notes, lifecycle status, and timestamps. Its supported types and statuses are constrained.
- [Reminder](./backend/app/models/reminder.py) stores user ownership, optional application link for general reminders, type/title/description, original reminder time, timezone, completion time, snooze time, status, and timestamps.
- [ApplicationActivity](./backend/app/models/application_activity.py) stores user/application ownership, an allowlisted event type, description, JSON metadata, and creation timestamp. No event rows are backfilled.

## 2. Existing models modified

- [Application](./backend/app/models/application.py) now has nullable timezone-aware `applied_at`, a composite `(user_id, id)` unique key for child ownership constraints, and relationships to status history, interviews, reminders, and activity.
- [User](./backend/app/models/user.py) now has relationships to interviews, reminders, and application activity.
- [models/__init__.py](./backend/app/models/__init__.py) registers and exports the new model classes.
- [test_models.py](./backend/tests/test_models.py) now expects the additional tables and application uniqueness constraints.

The existing application API/schema, status update behavior, job archive field, and frontend were not changed. The `applied_at` field remains null until Phase 19.3 service logic sets it on the first transition to `Applied`; it is not set on save and is not backfilled from `created_at`.

## 3. Ownership, relationships, and constraints

- Interview, reminder, and activity records carry `user_id` and enforce `(user_id, application_id)` against the owning application via composite foreign keys. A general reminder may have a null `application_id` and remains user-owned.
- Application, user, job, and child relationships use the existing cascade conventions. Application deletion cascades to its lifecycle records; archiving does not delete or detach them.
- An exact duplicate interview for the same application, start time, and title is rejected by a unique constraint. Other interview records remain unrestricted.
- Database checks constrain status/type/event values. Interview end-after-start and IANA timezone validation remain service-layer responsibilities for a future phase.
- Timestamps use `DateTime(timezone=True)`. Activity metadata uses SQLAlchemy JSON; the migration performs no synthetic history inserts.

## 4. Archive representation

Archive remains represented solely by the existing `Job.is_archived` field. No duplicate archive field was added to `Application` or the new lifecycle tables, and no existing archive behavior/API was changed. Related history/interviews/reminders remain attached when a job is archived.

The Phase 19.3+ services should consistently filter archived applications from active pipeline/reminder/analytics views while keeping their history accessible in an archived view. That query behavior is not implemented in this database-only phase.

## 5. Migration

Created [f31a9d8c2b47_add_application_lifecycle_records.py](./backend/alembic/versions/f31a9d8c2b47_add_application_lifecycle_records.py).

It adds nullable `applications.applied_at`, the composite owner key, and the four lifecycle tables with their constraints, foreign keys, and indexes. Upgrade preserves all existing applications and does not fabricate status history or activity. Downgrade drops the new lifecycle tables and `applied_at`/composite key; any Phase 19 data created in those new tables would be lost by downgrade. The migration was not run against Neon.

After backing up and reviewing deployment settings, deployment instructions are:

```powershell
cd backend
python -m alembic upgrade head
```

Downgrade to the Phase 18 revision is:

```powershell
python -m alembic downgrade e84c2a61f907
```

Use the downgrade only before relying on lifecycle data, or after exporting/backing it up.

## 6. Tests and verification

- Full backend test suite: **218 passed** (`python -m pytest -q`).
- Lifecycle-specific model and migration tests: **15 passed** (`tests/test_application_lifecycle_models.py`).
- Combined lifecycle/model relationship tests: **17 passed**.
- SQLite migration test: upgraded from a disposable pre-Phase-19 schema, verified new tables/column and cross-user FK rejection, downgraded, and confirmed the existing application row remained.
- Alembic head: `f31a9d8c2b47`.
- Offline migration SQL generation: passed; checked revision, new tables, `applied_at`, composite ownership FKs, and owner unique key.
- Pylance diagnostics: no diagnostics in the changed model, migration, or lifecycle test files.
- Frontend production build: not run; this phase does not change frontend code or API contracts.

The first full-suite run found that the existing `test_model_relationships_and_constraints` asserted an exact pre-Phase-19 table set. The test was updated to include the new registered models, then the complete suite passed.

## 7. Backward compatibility and remaining limitations

- Existing job/application endpoints and status values remain unchanged. Current APIs still do not accept new lifecycle stages; that belongs to Phase 19.3.
- Existing applications have `applied_at = NULL`; actual submission dates are unknown and intentionally remain unknown.
- Existing applications have no status history or activity events until future operations create them.
- No reminders are scheduled or delivered; there is no scheduler/worker in this phase.
- Status changes are not yet wired to `ApplicationStatusHistory` or `ApplicationActivity`.
- Interview/reschedule/reminder service validation, archive filtering consistency, and transactional event creation are deferred to Phase 19.3 and later.
- Manual production migration review and application smoke testing remain required before deployment.
