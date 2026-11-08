from datetime import datetime
from typing import Literal
from pydantic import BaseModel

AnalyticsPeriod = Literal["30d", "90d", "6m", "12m"]


class ConversionRate(BaseModel):
    numerator: int
    denominator: int
    rate_percent: float


class ApplicationConversions(BaseModel):
    saved_to_applied: ConversionRate
    applied_to_interview: ConversionRate
    interview_to_offer: ConversionRate
    application_to_offer: ConversionRate
    rejection_rate: ConversionRate


class ApplicationAnalytics(BaseModel):
    generated_at: datetime
    period: AnalyticsPeriod
    timezone: str
    period_start: datetime
    total_active_applications: int
    total_saved_jobs: int
    total_applied: int
    screening_count: int
    assessment_count: int
    interview_stage_count: int
    offer_count: int
    rejected_count: int
    withdrawn_count: int
    archived_count: int
    applications_created_in_period: int
    applications_submitted_in_period: int
    submitted_active_count: int
    status_distribution: dict[str, int]
    archived_status_distribution: dict[str, int]
    conversions: ApplicationConversions


class MonthlyApplicationTrend(BaseModel):
    month: str
    applications_created: int
    applications_submitted: int
    interviews_scheduled: int
    offers_received: int


class ApplicationTrendsResponse(BaseModel):
    generated_at: datetime
    period: AnalyticsPeriod
    timezone: str
    period_start: datetime
    monthly: list[MonthlyApplicationTrend]


class InterviewAnalytics(BaseModel):
    total_interviews: int
    upcoming_interviews: int
    completed_interviews: int
    cancelled_interviews: int
    by_type: dict[str, int]
    monthly: list[MonthlyApplicationTrend]
    interview_to_offer: ConversionRate


class ReminderAnalytics(BaseModel):
    pending_followups: int
    overdue_reminders: int


class AnalyticsSummaryResponse(BaseModel):
    applications: ApplicationAnalytics
    interviews: InterviewAnalytics
    reminders: ReminderAnalytics
    trends: ApplicationTrendsResponse
