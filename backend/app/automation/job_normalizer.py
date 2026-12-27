import re
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import HttpUrl, TypeAdapter, ValidationError

from app.schemas.automation import AutomationJobResult

DESCRIPTION_LIMIT = 12000
TRACKING_QUERY_PREFIXES = ("utm_",)
TRACKING_QUERY_KEYS = {"gh_src", "source", "ref", "lever-source"}


@dataclass(frozen=True)
class RawJobListing:
    title: object
    company: object
    location: object = None
    description: object = ""
    job_url: object = None
    source: object = ""
    source_job_id: object = None
    employment_type: object = None
    experience_level: object = None
    required_skills: object = None
    posted_at: object = None
    application_deadline: object = None
    apply_url: object = None
    work_mode: object = None
    salary_min: object = None
    salary_max: object = None
    salary_currency: object = None
    salary_period: object = None
    department: object = None
    team: object = None


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._ignored_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript"}:
            self._ignored_depth += 1
        elif tag.lower() in {"br", "p", "div", "li", "h1", "h2", "h3"}:
            self._parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript"} and self._ignored_depth:
            self._ignored_depth -= 1
        elif tag.lower() in {"p", "div", "li", "h1", "h2", "h3"}:
            self._parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._ignored_depth:
            self._parts.append(data)


def clean_text(value: object, *, limit: int | None = None) -> str:
    if not isinstance(value, str):
        return ""
    parser = _VisibleTextParser()
    parser.feed(value)
    parser.close()
    normalized = re.sub(r"\s+", " ", " ".join(parser._parts)).strip()
    if limit is not None:
        normalized = normalized[:limit].rstrip()
    return normalized


def canonicalize_job_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError("Job URLs must use HTTPS.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Job URLs cannot contain credentials.")
    hostname = parsed.hostname.lower().rstrip(".")
    if hostname.startswith("www."):
        hostname = hostname[4:]
    if hostname not in {
        "boards.greenhouse.io",
        "job-boards.greenhouse.io",
        "jobs.lever.co",
        "jobs.eu.lever.co",
        "jobs.ashbyhq.com",
        "himalayas.app",
        "jobicy.com",
        "remotive.com",
        "arbeitnow.com",
        "www.arbeitnow.com",
        "arbeitnow.co.uk",
        "arbeitnow.fr",
        "arbeitnow.de",
        "arbeitnow.es",
        "arbeitnow.nl",
        "arbeitnow.ch",
        "arbeitnow.at",
    }:
        raise ValueError("Job URL is not from an approved source.")
    port = parsed.port
    if port not in (None, 443):
        raise ValueError("Job URLs cannot use a non-standard port.")
    path = re.sub(r"/{2,}", "/", parsed.path).rstrip("/") or "/"
    query = [
        (key, item)
        for key, item in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.casefold().startswith(TRACKING_QUERY_PREFIXES)
        and key.casefold() not in TRACKING_QUERY_KEYS
    ]
    return urlunsplit(
        ("https", hostname, path, urlencode(sorted(query)), "")
    )


def canonical_job_identity(
    *,
    job_url: str | None,
    title: str,
    company: str,
    location: str | None,
) -> tuple[str, ...]:
    if job_url:
        try:
            return ("url", canonicalize_job_url(job_url))
        except ValueError:
            pass
    return (
        "fields",
        clean_text(company).casefold(),
        clean_text(title).casefold(),
        clean_text(location or "").casefold(),
    )


def normalize_experience_level(value: object, *, fallback_text: str = "") -> str | None:
    normalized = clean_text(value).casefold()
    aliases = {
        "fresher": "Fresher",
        "fresh graduate": "Fresher",
        "new graduate": "Fresher",
        "entry": "Entry-level",
        "entry level": "Entry-level",
        "entry-level": "Entry-level",
        "junior": "Entry-level",
        "intern": "Internship",
        "internship": "Internship",
        "mid": "Mid-level",
        "mid level": "Mid-level",
        "mid-level": "Mid-level",
        "senior": "Senior",
        "lead": "Senior",
        "executive": "Senior",
    }
    if normalized in aliases:
        return aliases[normalized]
    evidence = f"{normalized} {fallback_text.casefold()}"
    if re.search(r"\b(intern|internship)\b", evidence):
        return "Internship"
    if re.search(r"\b(fresher|fresh graduate|new grad(?:uate)?)\b", evidence):
        return "Fresher"
    if re.search(r"\b(entry[- ]level|junior)\b", evidence):
        return "Entry-level"
    if re.search(r"\b(senior|staff|principal|lead)\b", evidence):
        return "Senior"
    return None


def normalize_job(
    listing: RawJobListing,
    *,
    description_limit: int = DESCRIPTION_LIMIT,
) -> AutomationJobResult | None:
    title = clean_text(listing.title, limit=255)
    company = clean_text(listing.company, limit=255)
    source = clean_text(listing.source, limit=80)
    try:
        job_url = canonicalize_job_url(str(listing.job_url or ""))
        validated_url = TypeAdapter(HttpUrl).validate_python(job_url)
    except (ValueError, ValidationError):
        return None
    if not title or not company or not source:
        return None

    description = clean_text(listing.description, limit=description_limit)
    location = clean_text(listing.location, limit=255) or None
    employment_type = clean_text(listing.employment_type, limit=80) or None
    experience_level = normalize_experience_level(listing.experience_level)
    skills: list[str] = []
    raw_skills = listing.required_skills
    if isinstance(raw_skills, str):
        raw_skills = re.split(r"[,;\n]", raw_skills)
    if isinstance(raw_skills, list):
        seen: set[str] = set()
        for skill in raw_skills:
            cleaned = clean_text(skill, limit=50)
            if cleaned and cleaned.casefold() not in seen:
                skills.append(cleaned)
                seen.add(cleaned.casefold())

    def safe_datetime(value: object):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            timestamp = float(value)
            if timestamp > 1e12:
                timestamp /= 1000.0
            try:
                return datetime.fromtimestamp(timestamp, tz=UTC)
            except (OSError, OverflowError, ValueError):
                return None
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            return TypeAdapter(datetime).validate_python(value)
        except ValidationError:
            return None

    apply_url = None
    if isinstance(listing.apply_url, str) and listing.apply_url.strip():
        try:
            parsed_apply_url = urlsplit(listing.apply_url.strip())
            if parsed_apply_url.scheme == "https" and parsed_apply_url.hostname:
                apply_url = TypeAdapter(HttpUrl).validate_python(
                    listing.apply_url.strip()
                )
        except (ValueError, ValidationError):
            apply_url = None

    def safe_number(value: object) -> float | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value) if value >= 0 else None

    return AutomationJobResult(
        title=title,
        company=company,
        location=location,
        description=description,
        job_url=validated_url,
        source=source,
        source_job_id=clean_text(listing.source_job_id, limit=100) or None,
        employment_type=employment_type,
        experience_level=experience_level,
        required_skills=skills,
        posted_at=safe_datetime(listing.posted_at),
        application_deadline=safe_datetime(listing.application_deadline),
        apply_url=apply_url,
        work_mode=clean_text(listing.work_mode, limit=20).casefold() or None,
        salary_min=safe_number(listing.salary_min),
        salary_max=safe_number(listing.salary_max),
        salary_currency=clean_text(listing.salary_currency, limit=3).upper() or None,
        salary_period=clean_text(listing.salary_period, limit=20).casefold() or None,
        department=clean_text(listing.department, limit=255) or None,
        team=clean_text(listing.team, limit=255) or None,
    )
