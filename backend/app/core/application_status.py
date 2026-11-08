from enum import Enum


class ApplicationStatus(str, Enum):
    SAVED = "Saved"
    APPLIED = "Applied"
    SCREENING = "Screening"
    ASSESSMENT = "Assessment"
    INTERVIEW = "Interview"
    TECHNICAL_INTERVIEW = "Technical Interview"
    HR_INTERVIEW = "HR Interview"
    OFFERED = "Offered"
    REJECTED = "Rejected"
    WITHDRAWN = "Withdrawn"
    NOT_INTERESTED = "Not Interested"


APPLICATION_STATUSES = tuple(status.value for status in ApplicationStatus)
