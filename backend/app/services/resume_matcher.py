from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, inspect, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import (
    Application,
    Job,
    JobRecommendationRecord,
    Resume,
    ResumeAnalysisRecord,
    ResumeMatchProfile,
)
from app.services.resumes import (
    ResumeUploadError,
    extract_pdf_text,
    get_primary_resume,
    get_user_resume,
    _resume_pdf_bytes,
)

logger = logging.getLogger(__name__)

# Canonical technical skills mapped to regex patterns (word-boundary safe).
SKILL_PATTERNS: dict[str, str] = {
    "Python": r"\bpython\b",
    "JavaScript": r"\b(?:javascript|ecmascript|js)\b",
    "TypeScript": r"\b(?:typescript|ts)\b",
    "Java": r"\bjava\b(?!\s*script)",
    "C++": r"\bc\+\+\b",
    "C#": r"\bc#\b|\bcsharp\b",
    "Go": r"\bgolang\b|\bgo\s+(?:programming|developer|engineer|backend|api|services?)\b",
    "Rust": r"\brust\b",
    "PHP": r"\bphp\b",
    "Ruby": r"\bruby\b",
    "Kotlin": r"\bkotlin\b",
    "Swift": r"\bswift\b",
    "SQL": r"\bsql\b",
    "HTML": r"\bhtml5?\b",
    "CSS": r"\bcss3?\b",
    "React": r"\breact(?:\.js|js)?\b",
    "Next.js": r"\bnext(?:\.js|js)\b",
    "Vue.js": r"\bvue(?:\.js|js)?\b",
    "Angular": r"\bangular\b",
    "Tailwind CSS": r"\btailwind(?:\s*css)?\b",
    "Node.js": r"\bnode(?:\.js|js)\b",
    "Express.js": r"\bexpress(?:\.js|js)?\b",
    "FastAPI": r"\bfastapi\b",
    "Django": r"\bdjango\b",
    "Flask": r"\bflask\b",
    "Spring Boot": r"\bspring\s*boot\b",
    "GraphQL": r"\bgraphql\b",
    "REST API": r"\brest(?:ful)?\s*apis?\b",
    "PostgreSQL": r"\bpostgres(?:ql)?\b",
    "MySQL": r"\bmysql\b",
    "MongoDB": r"\bmongo(?:db)?\b",
    "SQLite": r"\bsqlite\b",
    "Redis": r"\bredis\b",
    "Firebase": r"\bfirebase\b",
    "Supabase": r"\bsupabase\b",
    "Prisma": r"\bprisma\b",
    "SQLAlchemy": r"\bsqlalchemy\b",
    "Alembic": r"\balembic\b",
    "Docker": r"\bdocker\b",
    "Kubernetes": r"\bkubernetes\b|\bk8s\b",
    "AWS": r"\baws\b|\bamazon web services\b",
    "Azure": r"\bazure\b",
    "GCP": r"\bgcp\b|\bgoogle cloud\b",
    "Terraform": r"\bterraform\b",
    "CI/CD": r"\bci\s*/\s*cd\b|\bgithub actions\b|\bjenkins\b",
    "Git": r"\bgit\b(?!\s*hub|\s*lab)",
    "GitHub": r"\bgithub\b",
    "Linux": r"\blinux\b",
    "Playwright": r"\bplaywright\b",
    "Selenium": r"\bselenium\b",
    "Pytest": r"\bpytest\b",
    "Vitest": r"\bvitest\b",
    "Jest": r"\bjest\b",
    "Pandas": r"\bpandas\b",
    "NumPy": r"\bnumpy\b",
    "Scikit-learn": r"\bscikit[- ]learn\b|\bsklearn\b",
    "TensorFlow": r"\btensorflow\b",
    "PyTorch": r"\bpytorch\b",
    "LangChain": r"\blangchain\b",
    "LangGraph": r"\blanggraph\b",
    "Machine Learning": r"\bmachine learning\b|\bml\b",
    "Deep Learning": r"\bdeep learning\b",
    "NLP": r"\bnlp\b|\bnatural language processing\b",
    "LLMs": r"\bllm(?:s)?\b|\blarge language models?\b|\bgemini\b|\bopenai\b",
    "Data Analysis": r"\bdata analysis\b|\bdata analytics\b",
    "Power BI": r"\bpower\s*bi\b",
    "Tableau": r"\btableau\b",
    "Microservices": r"\bmicroservices?\b",
    "System Design": r"\bsystem design\b",
    "Agile": r"\bagile\b|\bscrum\b",
    "Redux": r"\bredux\b",
    "Vite": r"\bvite\b",
    "Bootstrap": r"\bbootstrap\b",
    "Sass": r"\bsass\b|\bscss\b",
    "Nginx": r"\bnginx\b",
    "RabbitMQ": r"\brabbitmq\b",
    "Kafka": r"\bkafka\b",
    "Celery": r"\bcelery\b",
    "Figma": r"\bfigma\b",
    "Sketch": r"\bsketch\b",
    "Adobe XD": r"\badobe\s*xd\b",
    "Wireframing": r"\bwirefram(?:e|es|ing)\b",
    "Prototyping": r"\bprototyp(?:e|es|ing)\b",
    "User Research": r"\buser research\b|\bux research\b",
    "Design Systems": r"\bdesign systems?\b",
    "UX Design": r"\bux(?:\s+design)?\b|\buser experience\b",
    "UI Design": r"\bui(?:\s+design)?\b|\buser interface\b",
    "Product Design": r"\bproduct design(?:er)?\b",
    "Usability Testing": r"\busability testing\b",
    "Information Architecture": r"\binformation architecture\b",
    "Interaction Design": r"\binteraction design\b",
    "Accessibility": r"\baccessibility\b|\bwcag\b|\ba11y\b",
    "Framer": r"\bframer\b",
    "Miro": r"\bmiro\b",
    "Webflow": r"\bwebflow\b",
    "Visual Design": r"\bvisual design\b",
}

SOFT_SKILL_PATTERNS: dict[str, str] = {
    "Communication": r"\bcommunication\b",
    "Teamwork": r"\bteam(?:work| player| collaboration)\b",
    "Leadership": r"\bleadership\b|\bled a team\b",
    "Problem Solving": r"\bproblem[- ]solving\b",
    "Time Management": r"\btime management\b",
    "Adaptability": r"\badaptability\b|\badaptable\b",
    "Critical Thinking": r"\bcritical thinking\b",
    "Mentoring": r"\bmentor(?:ing|ship)?\b",
    "Collaboration": r"\bcollaborat(?:ion|ive|ing)\b",
    "Ownership": r"\bownership\b",
}

ROLE_SKILL_HINTS: dict[str, set[str]] = {
    "Full Stack Developer": {"JavaScript", "TypeScript", "React", "Node.js", "Python", "SQL", "HTML", "CSS"},
    "Python Developer": {"Python", "FastAPI", "Django", "Flask", "PostgreSQL", "SQL"},
    "Java Developer": {"Java", "Spring Boot", "SQL", "REST API"},
    "React Developer": {"React", "JavaScript", "TypeScript", "HTML", "CSS", "Tailwind CSS", "Redux"},
    "Backend Developer": {"Python", "Node.js", "Java", "Go", "FastAPI", "Express.js", "Spring Boot", "SQL", "PostgreSQL", "REST API"},
    "Frontend Developer": {"JavaScript", "TypeScript", "React", "Next.js", "Vue.js", "Angular", "HTML", "CSS", "Tailwind CSS"},
    "Software Engineer": {"Python", "Java", "JavaScript", "TypeScript", "C++", "Go", "Git", "SQL"},
    "AI/ML Engineer": {"Python", "Machine Learning", "Deep Learning", "TensorFlow", "PyTorch", "Scikit-learn", "LLMs", "LangChain", "LangGraph", "NLP"},
    "Data Analyst": {"SQL", "Python", "Pandas", "NumPy", "Data Analysis", "Power BI", "Tableau"},
    "DevOps Engineer": {"Docker", "Kubernetes", "AWS", "Azure", "GCP", "Terraform", "CI/CD", "Linux"},
    "QA Automation Engineer": {"Playwright", "Selenium", "Pytest", "Jest", "Vitest"},
    "Product Designer": {"Product Design", "Figma", "UX Design", "UI Design", "Prototyping", "Wireframing", "Design Systems", "User Research"},
    "UX Designer": {"UX Design", "User Research", "Wireframing", "Prototyping", "Usability Testing", "Information Architecture", "Figma"},
    "UI Designer": {"UI Design", "Figma", "Design Systems", "Visual Design", "Interaction Design", "Prototyping"},
}

EDUCATION_PATTERNS: list[tuple[str, str]] = [
    ("PhD", r"\bph\.?d\.?\b|\bdoctorate\b"),
    ("Master's", r"\bm\.?tech\b|\bm\.?s\.?\b|\bm\.?sc\.?\b|\bmaster(?:'s|s)?\b|\bmca\b|\bmba\b"),
    ("Bachelor's", r"\bb\.?tech\b|\bb\.?e\.?\b|\bb\.?s\.?\b|\bb\.?sc\.?\b|\bbachelor(?:'s|s)?\b|\bbca\b"),
    ("Computer Science", r"\bcomputer science\b|\binformation technology\b|\bsoftware engineering\b"),
    ("Data Science", r"\bdata science\b|\bartificial intelligence\b|\bmachine learning\b"),
]

CERTIFICATION_PATTERNS: dict[str, str] = {
    "AWS Certified": r"\baws\s+certified\b",
    "Azure Certified": r"\bazure\s+(?:fundamentals|certified|administrator)\b",
    "Google Cloud Certified": r"\bgoogle cloud certified\b",
    "PMP": r"\bpmp\b",
    "Scrum Master": r"\bscrum master\b|\bcsm\b",
}

COMPILED_SKILLS = {
    name: re.compile(pattern, re.IGNORECASE)
    for name, pattern in SKILL_PATTERNS.items()
}
COMPILED_SOFT = {
    name: re.compile(pattern, re.IGNORECASE)
    for name, pattern in SOFT_SKILL_PATTERNS.items()
}
COMPILED_EDUCATION = [
    (label, re.compile(pattern, re.IGNORECASE))
    for label, pattern in EDUCATION_PATTERNS
]
COMPILED_CERTS = {
    name: re.compile(pattern, re.IGNORECASE)
    for name, pattern in CERTIFICATION_PATTERNS.items()
}

SCORE_METHOD = (
    "Deterministic weighted score (0–100): technical skill overlap (45%), "
    "job-role relevance (20%), experience compatibility (15%), project/keyword "
    "relevance (10%), education match (5%), and location/employment fit (5%). "
    "When structured fields are absent, weights normalize across available signals."
)

EXPERIENCE_LEVEL_ORDER = {
    "internship": 0,
    "fresher": 0,
    "entry-level": 1,
    "entry_level": 1,
    "junior": 1,
    "mid-level": 2,
    "mid_level": 2,
    "senior": 3,
    "lead": 4,
}


def normalize_skill_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    seen: set[str] = set()
    result: list[str] = []
    for raw in values:
        if not isinstance(raw, str):
            continue
        cleaned = raw.strip()
        if not cleaned:
            continue
        canonical = cleaned
        for skill_name, regex in COMPILED_SKILLS.items():
            if regex.fullmatch(cleaned):
                canonical = skill_name
                break
        key = canonical.casefold()
        if key not in seen:
            seen.add(key)
            result.append(canonical)
    return result


def extract_skills_from_text(text: str) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    for name, regex in COMPILED_SKILLS.items():
        if regex.search(text):
            found.append(name)
    return found


def extract_experience_years(text: str) -> float | None:
    if not text:
        return None
    matches = re.findall(
        r"(\d{1,2}(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:experience|exp|working)?",
        text,
        flags=re.IGNORECASE,
    )
    numeric = [float(value) for value in matches if 0 <= float(value) <= 45]
    if numeric:
        return max(numeric)
    if re.search(r"\b(fresher|fresh graduate|new grad(?:uate)?|student|final year)\b", text, re.IGNORECASE):
        return 0.0
    if re.search(r"\b(intern|internship)\b", text, re.IGNORECASE):
        return 0.5
    # Estimate from date ranges like 2021 - 2024 or 2022 - Present
    current_year = datetime.now(UTC).year
    ranges = re.findall(
        r"\b(20\d{2}|19\d{2})\s*(?:[-–—]|to)\s*(20\d{2}|present|current|now)\b",
        text,
        flags=re.IGNORECASE,
    )
    total = 0.0
    for start_str, end_str in ranges:
        start = int(start_str)
        end = current_year if end_str.lower() in {"present", "current", "now"} else int(end_str)
        if 1990 <= start <= end <= current_year + 1 and (end - start) <= 25:
            total = max(total, float(end - start))
    return total if total > 0 else None


def infer_experience_level(years: float | None, text: str) -> str | None:
    if years is not None:
        if years == 0:
            return "Fresher"
        if years < 2:
            return "Entry-level"
        if years < 5:
            return "Mid-level"
        return "Senior"
    low = text.casefold()
    if re.search(r"\b(fresher|new grad(?:uate)?|fresh graduate)\b", low):
        return "Fresher"
    if re.search(r"\b(intern|internship)\b", low):
        return "Internship"
    if re.search(r"\b(entry[- ]level|junior|associate)\b", low):
        return "Entry-level"
    if re.search(r"\b(senior|staff|principal|lead)\b", low):
        return "Senior"
    return None


def suggest_roles(technical_skills: list[str], text: str = "") -> list[str]:
    skill_set = set(technical_skills)
    scored: list[tuple[int, str]] = []
    text_low = text.casefold()
    for role, required in ROLE_SKILL_HINTS.items():
        overlap = len(skill_set & required)
        title_bonus = 2 if role.casefold() in text_low else 0
        score = overlap + title_bonus
        if score >= 2:
            scored.append((score, role))
    scored.sort(key=lambda pair: (-pair[0], pair[1]))
    return [role for _, role in scored[:6]]


def extract_keywords(text: str) -> list[str]:
    stop = {
        "with", "from", "that", "this", "have", "will", "your", "team",
        "work", "using", "experience", "skills", "education", "project",
        "projects", "university", "college", "degree", "summary", "email",
        "phone", "about", "years", "year", "strong", "good", "knowledge",
        "building", "built", "developed", "designed", "implemented", "role",
        "software", "resume", "contact", "github", "linkedin", "present",
    }
    words = re.findall(r"[A-Za-z][A-Za-z0-9+#.-]{2,}", text)
    counts: dict[str, int] = {}
    for word in words:
        key = word.casefold()
        if key in stop or key.isdigit():
            continue
        counts[key] = counts.get(key, 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    return [word for word, _ in ranked[:30]]


def extract_resume_profile(text: str, extra_skills: list[str] | None = None) -> dict[str, Any]:
    cleaned = text or ""
    tech_skills = normalize_skill_list(
        extract_skills_from_text(cleaned) + (extra_skills or [])
    )
    soft_skills = [name for name, regex in COMPILED_SOFT.items() if regex.search(cleaned)]
    experience_years = extract_experience_years(cleaned)
    experience_level = infer_experience_level(experience_years, cleaned)
    education = [label for label, regex in COMPILED_EDUCATION if regex.search(cleaned)]
    certifications = [name for name, regex in COMPILED_CERTS.items() if regex.search(cleaned)]
    roles = suggest_roles(tech_skills, cleaned)
    keywords = extract_keywords(cleaned)
    return {
        "technical_skills": tech_skills,
        "soft_skills": soft_skills,
        "experience_years": experience_years,
        "experience_level": experience_level,
        "education": education,
        "certifications": certifications,
        "suggested_roles": roles,
        "keywords": keywords,
    }


def extract_job_skills(
    title: str,
    description: str,
    explicit_skills: list[str] | None = None,
) -> list[str]:
    combined = f"{title}\n{description}"
    return normalize_skill_list(
        list(explicit_skills or []) + extract_skills_from_text(combined)
    )


def _extract_job_experience_level(title: str, description: str, explicit_level: str | None) -> str | None:
    if explicit_level and explicit_level.strip():
        return explicit_level.strip()
    return infer_experience_level(None, f"{title} {description}")


def _experience_score(
    candidate_years: float | None,
    candidate_level: str | None,
    job_level: str | None,
    job_text: str,
) -> tuple[int, str]:
    job_years_match = re.search(
        r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)",
        job_text,
        flags=re.IGNORECASE,
    )
    required_years = float(job_years_match.group(1)) if job_years_match else None

    if required_years is not None and candidate_years is not None:
        if candidate_years >= required_years:
            return 100, "compatible"
        if required_years - candidate_years <= 1:
            return 78, "compatible"
        if required_years - candidate_years <= 2:
            return 50, "unknown"
        return 25, "incompatible"

    if candidate_level and job_level:
        cand_rank = EXPERIENCE_LEVEL_ORDER.get(candidate_level.casefold())
        job_rank = EXPERIENCE_LEVEL_ORDER.get(job_level.casefold())
        if cand_rank is not None and job_rank is not None:
            diff = cand_rank - job_rank
            if diff == 0:
                return 100, "compatible"
            if diff > 0:
                return 85, "compatible"
            if diff == -1:
                return 60, "unknown"
            return 30, "incompatible"

    if job_level and job_level.casefold() in {"fresher", "entry-level", "entry_level", "internship", "junior"}:
        return 75, "compatible"
    return 60, "unknown"


def score_job_against_profile(
    profile: dict[str, Any],
    *,
    title: str,
    company: str,
    description: str,
    location: str | None = None,
    explicit_skills: list[str] | None = None,
    experience_level: str | None = None,
    employment_type: str | None = None,
    work_mode: str | None = None,
    preferred_locations: list[str] | None = None,
    preferred_roles: list[str] | None = None,
    extra_skills: list[str] | None = None,
) -> dict[str, Any]:
    candidate_skills = normalize_skill_list(
        list(profile.get("technical_skills") or []) + list(extra_skills or [])
    )
    cand_skill_map = {skill.casefold(): skill for skill in candidate_skills}

    job_skills = extract_job_skills(title, description, explicit_skills)
    job_skill_map = {skill.casefold(): skill for skill in job_skills}

    matching_keys = sorted(cand_skill_map.keys() & job_skill_map.keys())
    missing_keys = sorted(job_skill_map.keys() - cand_skill_map.keys())
    matching_skills = [job_skill_map[k] for k in matching_keys]
    missing_skills = [job_skill_map[k] for k in missing_keys]

    # 1. Technical skill overlap (weight 45)
    skill_score: int | None = None
    if job_skill_map:
        skill_score = round((len(matching_keys) / len(job_skill_map)) * 100)

    # 2. Role/title relevance (weight 20)
    title_low = title.casefold()
    candidate_roles = [
        role.casefold()
        for role in (list(profile.get("suggested_roles") or []) + list(preferred_roles or []))
    ]
    role_score = 40
    if any(role in title_low or title_low in role for role in candidate_roles if role):
        role_score = 100
    else:
        role_tokens = set(re.findall(r"[a-z0-9+#.-]{2,}", " ".join(candidate_roles)))
        title_tokens = set(re.findall(r"[a-z0-9+#.-]{2,}", title_low))
        if role_tokens and title_tokens:
            overlap_tokens = role_tokens & title_tokens - {"developer", "engineer"}
            if overlap_tokens:
                role_score = 80
            elif role_tokens & title_tokens:
                role_score = 65

    # 3. Experience compatibility (weight 15)
    job_level = _extract_job_experience_level(title, description, experience_level)
    exp_score, exp_compatibility = _experience_score(
        profile.get("experience_years"),
        profile.get("experience_level"),
        job_level,
        f"{title} {description}",
    )

    # 4. Project / keyword relevance (weight 10)
    cand_keywords = set(profile.get("keywords") or [])
    job_keywords = set(extract_keywords(f"{title} {description}"))
    if cand_keywords and job_keywords:
        kw_ratio = len(cand_keywords & job_keywords) / min(len(job_keywords), 15)
        keyword_score = min(100, round(kw_ratio * 100))
    else:
        keyword_score = 50

    # 5. Education compatibility (weight 5)
    cand_edu = {item.casefold() for item in (profile.get("education") or [])}
    job_edu = {label.casefold() for label, regex in COMPILED_EDUCATION if regex.search(description)}
    if job_edu:
        education_score = 100 if (cand_edu & job_edu) else (60 if cand_edu else 50)
    else:
        education_score = 75 if cand_edu else 60

    # 6. Location / work-mode / employment preference (weight 5)
    preference_score = 70
    if work_mode and work_mode.casefold() == "remote":
        preference_score = 90
    elif preferred_locations and location:
        loc_low = location.casefold()
        preference_score = (
            100
            if any(pref.casefold() in loc_low for pref in preferred_locations if pref)
            else 55
        )
    elif employment_type:
        preference_score = 75

    # Combine deterministically, normalizing weights when structured skills are missing.
    weighted_components: list[tuple[float, int]] = [
        (20.0, role_score),
        (15.0, exp_score),
        (10.0, keyword_score),
        (5.0, education_score),
        (5.0, preference_score),
    ]
    if skill_score is not None:
        weighted_components.insert(0, (45.0, skill_score))
    total_weight = sum(weight for weight, _ in weighted_components)
    match_score = round(
        sum(weight * score for weight, score in weighted_components) / total_weight
    )
    match_score = max(0, min(100, match_score))

    reasons: list[str] = []
    if matching_skills:
        reasons.append(
            f"Matches {len(matching_skills)} of {len(job_skills)} detected skills "
            f"({', '.join(matching_skills[:6])})."
        )
    elif job_skills:
        reasons.append(
            f"No direct overlap found with {len(job_skills)} detected job skills."
        )
    else:
        reasons.append("Role matched on title, keywords, and experience signals.")
    if role_score >= 80:
        reasons.append(f"Title '{title}' aligns with your resume-suggested roles.")
    if exp_compatibility == "compatible":
        reasons.append("Experience level appears compatible.")
    elif exp_compatibility == "incompatible":
        reasons.append("Role may request more experience than detected in your resume.")
    if job_level:
        reasons.append(f"Target seniority: {job_level}.")

    learning_suggestions = [
        (
            f"Build familiarity or add project evidence for {skill}. "
            "It was not detected in your resume text."
        )
        for skill in missing_skills[:6]
    ]

    return {
        "match_score": match_score,
        "score_method": SCORE_METHOD,
        "matching_skills": matching_skills,
        "missing_skills": missing_skills,
        "experience_relevance": exp_score,
        "experience_compatibility": exp_compatibility,
        "relevant_experience": reasons[:3],
        "strengths": (
            [f"Matched skills: {', '.join(matching_skills[:6])}"]
            if matching_skills
            else (["Role aligns with suggested career track"] if role_score >= 80 else [])
        ),
        "weaknesses": (
            [f"Not detected in resume: {', '.join(missing_skills[:5])}"]
            if missing_skills
            else []
        ),
        "recommendations": learning_suggestions,
        "learning_suggestions": learning_suggestions,
        "explanation": " ".join(reasons),
        "breakdown": {
            "skill_score": skill_score if skill_score is not None else 0,
            "skills_detected_in_job": len(job_skills),
            "role_score": role_score,
            "experience_score": exp_score,
            "keyword_score": keyword_score,
            "education_score": education_score,
            "preference_score": preference_score,
        },
        "job_experience_level": job_level,
        "job_skills": job_skills,
    }


def _tables_available(db: Session) -> bool:
    try:
        bind = db.get_bind()
        if bind is None:
            return False
        names = set(inspect(bind).get_table_names())
        return {
            "resume_match_profiles",
            "job_recommendations",
        }.issubset(names)
    except Exception:
        return False


def _load_profile_for_resume(
    db: Session,
    user_id: int,
    resume: Resume,
    settings: Settings,
    *,
    extra_skills: list[str] | None = None,
) -> tuple[dict[str, Any], str | None]:
    """Return (profile_dict, error_message) without throwing on missing bytes."""
    analysis_skills: list[str] = []
    latest_analysis = db.scalar(
        select(ResumeAnalysisRecord)
        .where(ResumeAnalysisRecord.resume_id == resume.id)
        .order_by(ResumeAnalysisRecord.created_at.desc(), ResumeAnalysisRecord.id.desc())
        .limit(1)
    )
    if latest_analysis and isinstance(latest_analysis.analysis_json, dict):
        raw_skills = latest_analysis.analysis_json.get("technical_skills")
        if isinstance(raw_skills, list):
            analysis_skills = [str(item) for item in raw_skills if isinstance(item, str)]

    try:
        pdf_bytes = _resume_pdf_bytes(resume, settings)
        extraction = extract_pdf_text(pdf_bytes)
        if extraction.status != "extracted":
            return (
                extract_resume_profile("", extra_skills=analysis_skills + (extra_skills or [])),
                extraction.message or "No selectable text found in this PDF.",
            )
        return (
            extract_resume_profile(
                extraction.text,
                extra_skills=analysis_skills + (extra_skills or []),
            ),
            None,
        )
    except ResumeUploadError as exc:
        if analysis_skills or extra_skills:
            return (
                extract_resume_profile("", extra_skills=analysis_skills + (extra_skills or [])),
                None,
            )
        return extract_resume_profile(""), exc.message


def run_deterministic_matching_for_resume(
    db: Session,
    user_id: int,
    resume_id: int,
    settings: Settings,
    *,
    extra_skills: list[str] | None = None,
) -> dict[str, Any]:
    resume = db.scalar(
        select(Resume).where(Resume.id == resume_id, Resume.user_id == user_id)
    )
    if resume is None:
        raise ResumeUploadError(404, "resume_not_found", "Resume not found.")

    persist = _tables_available(db)
    now = datetime.now(UTC)
    profile_row: ResumeMatchProfile | None = None
    if persist:
        profile_row = db.scalar(
            select(ResumeMatchProfile).where(
                ResumeMatchProfile.resume_id == resume.id,
                ResumeMatchProfile.user_id == user_id,
            )
        )
        if profile_row is None:
            profile_row = ResumeMatchProfile(
                user_id=user_id,
                resume_id=resume.id,
                status="processing",
                profile_json={},
            )
            db.add(profile_row)
        else:
            profile_row.status = "processing"
            profile_row.error_message = None
        db.commit()

    profile, extraction_error = _load_profile_for_resume(
        db,
        user_id,
        resume,
        settings,
        extra_skills=extra_skills,
    )
    if extraction_error and not profile.get("technical_skills"):
        if persist and profile_row is not None:
            profile_row.status = "failed"
            profile_row.profile_json = profile
            profile_row.error_message = extraction_error
            profile_row.matched_count = 0
            db.commit()
        return {
            "resume_id": resume.id,
            "status": "failed",
            "profile": profile,
            "matched_count": 0,
            "matched_at": None,
            "error": extraction_error,
            "persisted": persist,
        }

    jobs_rows = db.execute(
        select(Job, Application.status)
        .outerjoin(
            Application,
            and_(Application.job_id == Job.id, Application.user_id == user_id),
        )
        .where(Job.user_id == user_id, Job.is_archived.is_(False))
        .order_by(Job.created_at.desc(), Job.id.desc())
    ).all()

    matched_items: list[dict[str, Any]] = []
    for job, app_status in jobs_rows:
        if not job.description or not job.description.strip():
            continue
        scored = score_job_against_profile(
            profile,
            title=job.title,
            company=job.company,
            description=job.description,
            location=job.location,
            explicit_skills=job.skills or [],
            experience_level=job.experience_level,
            employment_type=job.employment_type,
            work_mode=job.work_mode,
            extra_skills=extra_skills,
        )
        if persist:
            existing = db.scalar(
                select(JobRecommendationRecord).where(
                    JobRecommendationRecord.user_id == user_id,
                    JobRecommendationRecord.resume_id == resume.id,
                    JobRecommendationRecord.job_id == job.id,
                )
            )
            if existing is None:
                db.add(
                    JobRecommendationRecord(
                        user_id=user_id,
                        resume_id=resume.id,
                        job_id=job.id,
                        match_score=scored["match_score"],
                        matching_skills=scored["matching_skills"],
                        missing_skills=scored["missing_skills"],
                        breakdown_json=scored["breakdown"],
                        experience_compatibility=scored["experience_compatibility"],
                        explanation=scored["explanation"],
                    )
                )
            else:
                existing.match_score = scored["match_score"]
                existing.matching_skills = scored["matching_skills"]
                existing.missing_skills = scored["missing_skills"]
                existing.breakdown_json = scored["breakdown"]
                existing.experience_compatibility = scored["experience_compatibility"]
                existing.explanation = scored["explanation"]

        matched_items.append(
            {
                "job_id": job.id,
                "title": job.title,
                "company": job.company,
                "location": job.location,
                "job_url": job.job_url,
                "apply_url": job.apply_url,
                "employment_type": job.employment_type,
                "experience_level": job.experience_level or scored["job_experience_level"],
                "work_mode": job.work_mode,
                "salary_min": job.salary_min,
                "salary_max": job.salary_max,
                "salary_currency": job.salary_currency,
                "salary_period": job.salary_period,
                "required_skills": scored["job_skills"],
                "created_at": job.created_at,
                "application_status": app_status or "Saved",
                "has_application": app_status is not None,
                "provider": job.provider,
                "source_type": job.source_type,
                **scored,
            }
        )

    if persist and profile_row is not None:
        profile_row.status = "completed"
        profile_row.profile_json = profile
        profile_row.matched_count = len(matched_items)
        profile_row.error_message = None
        profile_row.matched_at = now
        try:
            db.commit()
        except SQLAlchemyError:
            db.rollback()
            raise

    return {
        "resume_id": resume.id,
        "status": "completed",
        "profile": profile,
        "matched_count": len(matched_items),
        "matched_at": now,
        "error": None,
        "persisted": persist,
        "items": matched_items,
    }


def trigger_background_resume_match(user_id: int, resume_id: int) -> None:
    """Safe background task entrypoint that opens its own DB session."""
    from app.core.config import get_settings
    from app.database.session import SessionLocal

    db = SessionLocal()
    try:
        run_deterministic_matching_for_resume(db, user_id, resume_id, get_settings())
    except Exception:
        db.rollback()
        logger.warning(
            "Background resume matching failed for resume_id=%s",
            resume_id,
            exc_info=True,
        )
    finally:
        db.close()


def get_resume_match_status(
    db: Session,
    user_id: int,
    settings: Settings,
    *,
    resume_id: int | None = None,
) -> dict[str, Any]:
    if resume_id is None:
        primary = get_primary_resume(db, user_id)
        if primary is None:
            raise ResumeUploadError(
                404,
                "resume_not_found",
                "Upload a resume before checking matching status.",
            )
        resume = primary
    else:
        resume = db.scalar(
            select(Resume).where(Resume.id == resume_id, Resume.user_id == user_id)
        )
        if resume is None:
            raise ResumeUploadError(404, "resume_not_found", "Resume not found.")

    if _tables_available(db):
        record = db.scalar(
            select(ResumeMatchProfile).where(
                ResumeMatchProfile.resume_id == resume.id,
                ResumeMatchProfile.user_id == user_id,
            )
        )
        if record is not None:
            return {
                "resume_id": resume.id,
                "resume_file_name": resume.file_name,
                "status": record.status,
                "extracted_profile": record.profile_json,
                "matched_count": record.matched_count,
                "matched_at": record.matched_at,
                "error": record.error_message,
                "persisted": True,
            }

    profile, extraction_error = _load_profile_for_resume(db, user_id, resume, settings)
    return {
        "resume_id": resume.id,
        "resume_file_name": resume.file_name,
        "status": "failed" if (extraction_error and not profile.get("technical_skills")) else "ready",
        "extracted_profile": profile,
        "matched_count": 0,
        "matched_at": None,
        "error": extraction_error,
        "persisted": False,
    }


def list_deterministic_recommendations(
    db: Session,
    user_id: int,
    settings: Settings,
    *,
    resume_id: int | None = None,
    min_score: int = 0,
    role: str | None = None,
    location: str | None = None,
    experience: str | None = None,
    employment_type: str | None = None,
    skill: str | None = None,
    sort: str = "match_score",
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    if resume_id is None:
        primary = get_primary_resume(db, user_id)
        if primary is None:
            raise ResumeUploadError(
                404,
                "resume_not_found",
                "Upload a resume before requesting job recommendations.",
            )
        resume_id = primary.id

    resume = db.scalar(
        select(Resume).where(Resume.id == resume_id, Resume.user_id == user_id)
    )
    if resume is None:
        raise ResumeUploadError(404, "resume_not_found", "Resume not found.")

    result = run_deterministic_matching_for_resume(db, user_id, resume.id, settings)
    items = list(result.get("items") or [])
    total_jobs = len(items)

    # Apply filters
    role_q = role.strip().casefold() if role else ""
    loc_q = location.strip().casefold() if location else ""
    exp_q = experience.strip().casefold() if experience else ""
    emp_q = employment_type.strip().casefold() if employment_type else ""
    skill_q = skill.strip().casefold() if skill else ""

    filtered: list[dict[str, Any]] = []
    for item in items:
        if item["match_score"] < min_score:
            continue
        if role_q and role_q not in f"{item['title']} {item['company']}".casefold():
            continue
        if loc_q and loc_q not in (item.get("location") or "").casefold():
            continue
        if exp_q and exp_q not in (item.get("experience_level") or "").casefold():
            continue
        if emp_q and emp_q != (item.get("employment_type") or "").casefold():
            continue
        if skill_q:
            all_skills = " ".join(
                list(item.get("required_skills") or [])
                + list(item.get("matching_skills") or [])
            ).casefold()
            if skill_q not in all_skills:
                continue
        filtered.append(item)

    if sort == "alphabetical":
        filtered.sort(key=lambda x: (x["title"].casefold(), x["company"].casefold()))
    elif sort == "newest":
        filtered.sort(
            key=lambda x: x["created_at"],
            reverse=True,
        )
    else:
        filtered.sort(
            key=lambda x: (-x["match_score"], x["title"].casefold(), x["job_id"])
        )

    page_items = filtered[offset : offset + limit]
    return {
        "resume_id": resume.id,
        "resume_file_name": resume.file_name,
        "status": result["status"],
        "error": result["error"],
        "persisted": result["persisted"],
        "matched_at": result["matched_at"],
        "extracted_profile": result["profile"],
        "total_jobs": total_jobs,
        "filtered_total": len(filtered),
        "jobs_evaluated": len(filtered),
        "skipped_jobs": max(0, total_jobs - len(items)),
        "offset": offset,
        "limit": limit,
        "has_more": (offset + len(page_items)) < len(filtered),
        "recommendations": page_items,
    }
