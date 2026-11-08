# Phase 19.7 — Application Analytics and Career Insights

**Status:** Implemented; focused verification passed.  
**Data source:** Authenticated user's persisted applications, jobs, status history, interviews, reminders, and activity.  
**Migration:** None added.  
**Production database:** Not accessed or modified.

## Authenticated APIs

| Method and path | Behavior |
|---|---|
| `GET /api/v1/analytics/applications` | Application counts, archived counts, period counts, status distributions, and conversion rates |
| `GET /api/v1/analytics/applications/trends` | Monthly tracker creation, submission, interview-scheduled, and offer-received counts |
| `GET /api/v1/analytics/interviews` | Interview totals, upcoming/completed/cancelled, distribution by type, and monthly series |
| `GET /api/v1/analytics/summary` | Combined application, interview, reminder, and trend results |

Query parameters: `period=30d|90d|6m|12m` (default `90d`) and `timezone=<IANA zone>` (default `UTC`). Invalid zones and periods return validation errors. The response includes the selected zone, reporting period start, and generation timestamp.

## Metric definitions

- **Active applications:** Non-archived rows currently in Applied, Screening, Assessment, Interview, Technical Interview, or HR Interview. Saved and terminal/outcome statuses are not active.
- **Saved jobs:** Non-archived rows currently Saved with no recorded `applied_at`.
- **Total applied:** Non-archived applications with non-null `applied_at`, including applications now rejected, offered, or withdrawn. Legacy rows without a known submission timestamp are not inferred from `created_at`.
- **Status distribution:** Current statuses for non-archived applications. Archived totals and archived status distribution are separate.
- **Created in period:** Tracker rows by `Application.created_at`, not claimed to be submission dates.
- **Submitted in period:** Non-archived rows by `applied_at`.
- **Saved-to-applied:** Recorded `applied_at` rows divided by non-archived tracker rows other than Not Interested. This is limited by historic `applied_at` coverage.
- **Applied-to-interview:** Submitted, non-archived rows whose current status is not Withdrawn/Not Interested and which have a non-cancelled interview, an interview-stage status-history transition, or a current interview-stage status, divided by submitted active rows.
- **Interview-to-offer:** Those submitted interview-stage rows currently Offered divided by submitted interview-stage rows. A completed interview alone is not treated as a successful outcome.
- **Application-to-offer / rejection:** Submitted, non-archived rows currently Offered / Rejected divided by submitted active rows.
- Zero denominators produce `0%` and are returned explicitly.
- **Upcoming interviews:** Scheduled/rescheduled interviews starting at or after now, attached to non-archived applications not currently Withdrawn/Not Interested.
- **Interview totals/distribution:** All interview lifecycle statuses on non-archived, non-withdrawn/not-interested applications; completed and cancelled counts are reported separately.
- **Pending follow-ups:** Pending recruiter/application follow-up reminders associated with non-archived, non-withdrawn/not-interested applications.
- **Overdue reminders:** Pending reminders whose effective time (`snoozed_until` or `remind_at`) is before now; general reminders are included, archived-application reminders are excluded.
- **Periods:** `30d` and `90d` are rolling local-time windows. `6m` and `12m` include the current calendar month plus the prior five/eleven full calendar months. Month keys are emitted consistently, including zero-value months.

PostgreSQL uses database grouping and timezone-aware `date_trunc` for monthly results. SQLite tests use bounded timestamp queries and group those returned dates in the requested IANA zone. Other metrics use SQL counts/grouping and correlated existence checks; no Gemini or external-service calls are made.

## Files created and modified

**Created**

- [analytics.py schemas](./backend/app/schemas/analytics.py)
- [analytics.py service](./backend/app/services/analytics.py)
- [analytics.py endpoint](./backend/app/api/v1/endpoints/analytics.py)
- [test_analytics_api.py](./backend/tests/test_analytics_api.py)
- [PHASE_19_7_IMPLEMENTATION_REPORT.md](./PHASE_19_7_IMPLEMENTATION_REPORT.md)

**Modified**

- [router.py](./backend/app/api/v1/router.py)

## Verification

- Analytics API/calculation tests: **3 passed**.
- Tests cover an empty account and zero denominators, current statuses and conversion calculations, archived exclusion, distinct-user isolation, interview/reminder aggregates, invalid periods/timezones, and Asia/Kolkata month-boundary grouping.
- Pylance diagnostics: no diagnostics in the analytics schema, service, or endpoint.
- No migration or external AI/provider call was needed.

## Limitations

- Conversion metrics that rely on `applied_at` cannot reconstruct real submission dates for legacy applications that predate Phase 19.3 recording. These records remain unclassified rather than being assigned fabricated dates.
- Interview-stage evidence is incomplete for pre-history data if an application was previously moved through a stage but has neither an interview record nor a persisted status-history entry.
- Monthly offers count recorded `offer_received` activity events; no historical offer event is synthesized from current Offered status.
- Calendar charts and frontend visualization are implemented in Phase 19.8.
