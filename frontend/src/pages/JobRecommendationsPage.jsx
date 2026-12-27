import {
  AlertCircle,
  ArrowUpRight,
  BookOpenCheck,
  BriefcaseBusiness,
  CheckCircle2,
  ExternalLink,
  FileSearch,
  LoaderCircle,
  MapPin,
  RefreshCw,
  Search,
  Sparkles,
  Target,
  X,
} from "lucide-react";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Link, useSearchParams } from "react-router-dom";
import PageHeader from "../components/PageHeader.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import {
  getJobById,
  getMatchedRecommendations,
  getRecommendations,
  refreshResumeMatches,
} from "../services/jobService.js";
import { getResumes } from "../services/resumeService.js";

const PAGE_SIZE = 10;
const STRONG_MATCH_MIN = 80;
const GOOD_MATCH_MIN = 60;

function getErrorMessage(error) {
  const status = error?.response?.status;
  const code =
    error?.response?.data?.error?.code ||
    error?.response?.data?.detail?.code;
  if (status === 401) return "Your session expired. Sign in again to continue.";
  if (status === 403) return "You don’t have permission to access this resume.";
  if (status === 404 && code === "resume_not_found") {
    return "This resume is unavailable. Select another resume or upload one.";
  }
  if (status === 404) return "A saved job could not be found. Refresh and retry.";
  if (status === 422 && code === "empty_resume_text") {
    return "No selectable text was found in this PDF. Scanned PDFs cannot be matched.";
  }
  if (status === 422) return "The selected resume or job data could not be evaluated.";
  if (status === 429) return "AI matching is rate limited. Wait briefly and try again.";
  if (status === 502) return "The AI provider could not complete matching right now.";
  if (status === 503) return "The database or matching service is temporarily unavailable.";
  if (status >= 500) return "The server could not complete this request.";
  if (error?.response) return "The request could not be completed.";
  return "Could not reach the server. Check your connection and try again.";
}

function categoryFor(score) {
  if (score >= STRONG_MATCH_MIN) return "Strong matches";
  if (score >= GOOD_MATCH_MIN) return "Good matches";
  return "Other matches";
}

function formatSalary(job) {
  if (job.salary_min == null && job.salary_max == null) return null;
  const currency = job.salary_currency || "";
  const period = job.salary_period ? ` / ${job.salary_period}` : "";
  if (job.salary_min != null && job.salary_max != null) {
    return `${currency} ${job.salary_min.toLocaleString()}–${job.salary_max.toLocaleString()}${period}`.trim();
  }
  const value = job.salary_min ?? job.salary_max;
  return `${currency} ${value.toLocaleString()}${period}`.trim();
}

function ScoreRing({ value }) {
  const color =
    value >= STRONG_MATCH_MIN
      ? "#34d399"
      : value >= GOOD_MATCH_MIN
        ? "#a78bfa"
        : "#fbbf24";
  return (
    <div
      aria-label={`${value}% match`}
      className="flex size-14 shrink-0 items-center justify-center rounded-full"
      role="img"
      style={{
        background: `conic-gradient(${color} ${value * 3.6}deg, #ffffff14 0deg)`,
      }}
    >
      <span className="flex size-11 items-center justify-center rounded-full bg-[#11111a] text-xs font-semibold text-white">
        {value}%
      </span>
    </div>
  );
}

function BreakdownBars({ breakdown }) {
  if (!breakdown) return null;
  const rows = [
    ["Skills", breakdown.skill_score],
    ["Role", breakdown.role_score],
    ["Experience", breakdown.experience_score],
    ["Keywords", breakdown.keyword_score],
    ["Education", breakdown.education_score],
    ["Preferences", breakdown.preference_score],
  ];
  return (
    <div className="mt-4 rounded-xl border border-white/[0.06] bg-black/20 p-3">
      <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
        Score breakdown
      </p>
      <div className="mt-2.5 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {rows.map(([label, score]) => (
          <div key={label}>
            <div className="mb-1 flex items-center justify-between text-[10px]">
              <span className="text-slate-400">{label}</span>
              <span className="tabular-nums text-slate-200">{score}%</span>
            </div>
            <div className="h-1.5 overflow-hidden rounded-full bg-white/[0.08]">
              <div
                className="h-full rounded-full bg-violet-400"
                style={{ width: `${Math.min(100, Math.max(0, score || 0))}%` }}
              />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function SkillList({ title, skills, note, tone = "neutral" }) {
  const pillClass =
    tone === "match"
      ? "border-emerald-400/20 bg-emerald-400/[0.08] text-emerald-200"
      : tone === "missing"
        ? "border-amber-400/20 bg-amber-400/[0.06] text-amber-200"
        : "border-white/[0.06] bg-white/[0.03] text-slate-300";

  return (
    <div className="min-w-0">
      <h3 className="text-[11px] font-semibold text-slate-300">{title}</h3>
      {note && <p className="mt-1 text-[10px] leading-4 text-slate-600">{note}</p>}
      {Array.isArray(skills) && skills.length ? (
        <ul className="mt-2 flex flex-wrap gap-1.5">
          {skills.map((skill, index) => (
            <li
              className={`max-w-full break-words rounded-md border px-2 py-1 text-[10px] ${pillClass}`}
              key={`${title}-${index}-${skill}`}
            >
              {skill}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-[10px] text-slate-600">None detected.</p>
      )}
    </div>
  );
}

function JobDetails({ details, loading, error, onRetry, onClose }) {
  if (loading) {
    return (
      <p className="mt-4 flex items-center gap-2 text-xs text-slate-500" role="status">
        <LoaderCircle className="animate-spin" size={14} />
        Loading job details…
      </p>
    );
  }
  if (error) {
    return (
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-rose-300" role="alert">{error}</p>
        <button
          className="text-xs text-violet-300 hover:text-violet-200"
          onClick={onRetry}
          type="button"
        >
          Retry
        </button>
      </div>
    );
  }
  if (!details) return null;
  return (
    <div className="mt-4 border-t border-white/[0.06] pt-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-xs font-semibold text-slate-200">
            {details.title} · {details.company}
          </h3>
          <p className="mt-1 text-[10px] text-slate-500">
            {details.location || "Location not provided"} · Application status:{" "}
            {details.application_status}
          </p>
        </div>
        <div className="flex items-center gap-3">
          {details.job_url && (
            <a
              className="inline-flex items-center gap-1 text-[10px] text-violet-300 hover:text-violet-200"
              href={details.job_url}
              rel="noreferrer"
              target="_blank"
            >
              Original listing <ExternalLink size={12} />
            </a>
          )}
          <button
            aria-label="Close job details"
            className="rounded-md p-1 text-slate-500 hover:bg-white/[0.05] hover:text-white"
            onClick={onClose}
            type="button"
          >
            <X size={14} />
          </button>
        </div>
      </div>
      <h4 className="mt-4 text-[11px] font-semibold text-slate-300">
        Job description
      </h4>
      <p className="mt-2 whitespace-pre-wrap break-words text-xs leading-5 text-slate-400">
        {details.description}
      </p>
    </div>
  );
}

export default function JobRecommendationsPage() {
  const { user } = useAuth();
  const [searchParams] = useSearchParams();
  const queryJobId = searchParams.get("job_id");
  const [engine, setEngine] = useState("deterministic");
  const [resumes, setResumes] = useState([]);
  const [selectedResumeId, setSelectedResumeId] = useState("");
  const [resumeLoading, setResumeLoading] = useState(true);
  const [resumeError, setResumeError] = useState("");
  const [profile, setProfile] = useState(null);
  const [matchStatus, setMatchStatus] = useState("");
  const [matchedAt, setMatchedAt] = useState(null);
  const [recommendations, setRecommendations] = useState([]);
  const [totalJobs, setTotalJobs] = useState(0);
  const [jobsEvaluated, setJobsEvaluated] = useState(0);
  const [skippedJobs, setSkippedJobs] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [nextOffset, setNextOffset] = useState(0);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");
  const [minScore, setMinScore] = useState("0");
  const [locationFilter, setLocationFilter] = useState("");
  const [experienceFilter, setExperienceFilter] = useState("");
  const [skillFilter, setSkillFilter] = useState("");
  const [employmentFilter, setEmploymentFilter] = useState("");
  const [sortBy, setSortBy] = useState("match");
  const [detailsId, setDetailsId] = useState(null);
  const [details, setDetails] = useState(null);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const [detailsError, setDetailsError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const loadMoreController = useRef(null);
  const autoOpenedJob = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    setResumeLoading(true);
    setResumeError("");
    getResumes({ signal: controller.signal })
      .then((items) => {
        const list = Array.isArray(items) ? items : [];
        setResumes(list);
        setSelectedResumeId((current) => {
          if (list.some((resume) => String(resume.id) === current)) {
            return current;
          }
          const primary = list.find((resume) => resume.is_primary);
          return primary ? String(primary.id) : list.length ? String(list[0].id) : "";
        });
      })
      .catch((requestError) => {
        if (requestError?.code !== "ERR_CANCELED") {
          setResumeError(getErrorMessage(requestError));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setResumeLoading(false);
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!selectedResumeId) {
      setRecommendations([]);
      setProfile(null);
      setTotalJobs(0);
      setJobsEvaluated(0);
      setSkippedJobs(0);
      setHasMore(false);
      setNextOffset(0);
      return undefined;
    }

    const controller = new AbortController();
    setLoading(true);
    setLoadingMore(false);
    setError("");
    setDetailsId(null);
    setDetails(null);

    const request =
      engine === "ai"
        ? getRecommendations({
            userId: user?.id,
            resumeId: Number(selectedResumeId),
            limit: 5,
            offset: 0,
            signal: controller.signal,
            forceRefresh: refreshKey > 0,
          })
        : getMatchedRecommendations({
            resumeId: Number(selectedResumeId),
            limit: PAGE_SIZE,
            offset: 0,
            signal: controller.signal,
          });

    request
      .then((response) => {
        setRecommendations(
          Array.isArray(response.recommendations) ? response.recommendations : [],
        );
        setProfile(response.extracted_profile || null);
        setMatchStatus(response.status || "completed");
        setMatchedAt(response.matched_at || null);
        setTotalJobs(response.total_jobs ?? 0);
        setJobsEvaluated(response.jobs_evaluated ?? 0);
        setSkippedJobs(response.skipped_jobs ?? 0);
        setHasMore(Boolean(response.has_more));
        setNextOffset((response.offset ?? 0) + (response.limit ?? PAGE_SIZE));
        if (response.error) {
          setError(response.error);
        }
      })
      .catch((requestError) => {
        if (requestError?.code !== "ERR_CANCELED") {
          setError(getErrorMessage(requestError));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => {
      controller.abort();
      loadMoreController.current?.abort();
    };
  }, [engine, refreshKey, selectedResumeId, user?.id]);

  const loadDetails = useCallback(async (jobId) => {
    setDetailsId(jobId);
    setDetails(null);
    setDetailsError("");
    setDetailsLoading(true);
    try {
      setDetails(await getJobById(jobId));
    } catch (requestError) {
      setDetailsError(getErrorMessage(requestError));
    } finally {
      setDetailsLoading(false);
    }
  }, []);

  const openDetails = useCallback(
    async (jobId) => {
      if (detailsId === jobId) {
        setDetailsId(null);
        setDetails(null);
        setDetailsError("");
        return;
      }
      await loadDetails(jobId);
    },
    [detailsId, loadDetails],
  );

  useEffect(() => {
    const requestedId = Number(queryJobId);
    if (
      !requestedId ||
      loading ||
      !recommendations.some((job) => job.job_id === requestedId) ||
      autoOpenedJob.current === requestedId
    ) {
      return;
    }
    autoOpenedJob.current = requestedId;
    void openDetails(requestedId);
  }, [loading, openDetails, queryJobId, recommendations]);

  const availableLocations = useMemo(
    () =>
      [...new Set(recommendations.map((job) => job.location).filter(Boolean))].sort(
        (a, b) => a.localeCompare(b),
      ),
    [recommendations],
  );

  const visibleRecommendations = useMemo(() => {
    const normalized = search.trim().toLocaleLowerCase();
    const skillQuery = skillFilter.trim().toLocaleLowerCase();
    const expQuery = experienceFilter.trim().toLocaleLowerCase();
    const empQuery = employmentFilter.trim().toLocaleLowerCase();
    const minimum = Number(minScore) || 0;

    return recommendations
      .filter((job) => {
        const matchesSearch =
          !normalized ||
          `${job.title} ${job.company}`.toLocaleLowerCase().includes(normalized);
        const matchesScore = job.match_score >= minimum;
        const matchesLocation =
          !locationFilter || job.location === locationFilter;
        const matchesExp =
          !expQuery ||
          (job.experience_level || "").toLocaleLowerCase().includes(expQuery);
        const matchesEmp =
          !empQuery ||
          (job.employment_type || "").toLocaleLowerCase() === empQuery;
        const matchesSkill =
          !skillQuery ||
          [...(job.matching_skills || []), ...(job.required_skills || [])]
            .join(" ")
            .toLocaleLowerCase()
            .includes(skillQuery);
        return (
          matchesSearch &&
          matchesScore &&
          matchesLocation &&
          matchesExp &&
          matchesEmp &&
          matchesSkill
        );
      })
      .sort((a, b) =>
        sortBy === "alphabetical"
          ? a.title.localeCompare(b.title) || a.company.localeCompare(b.company)
          : b.match_score - a.match_score ||
            a.title.localeCompare(b.title) ||
            a.job_id - b.job_id,
      );
  }, [
    employmentFilter,
    experienceFilter,
    locationFilter,
    minScore,
    recommendations,
    search,
    skillFilter,
    sortBy,
  ]);

  const strongCount = recommendations.filter(
    (job) => job.match_score >= STRONG_MATCH_MIN,
  ).length;
  const bestScore = recommendations.length
    ? Math.max(...recommendations.map((job) => job.match_score))
    : null;

  async function loadMore() {
    if (!hasMore || loadingMore || !selectedResumeId) return;
    const controller = new AbortController();
    loadMoreController.current?.abort();
    loadMoreController.current = controller;
    setLoadingMore(true);
    setError("");
    try {
      const response =
        engine === "ai"
          ? await getRecommendations({
              userId: user?.id,
              resumeId: Number(selectedResumeId),
              limit: 5,
              offset: nextOffset,
              signal: controller.signal,
            })
          : await getMatchedRecommendations({
              resumeId: Number(selectedResumeId),
              limit: PAGE_SIZE,
              offset: nextOffset,
              signal: controller.signal,
            });
      setRecommendations((current) => [
        ...current,
        ...(response.recommendations || []).filter(
          (item) => !current.some((existing) => existing.job_id === item.job_id),
        ),
      ]);
      setJobsEvaluated((current) => current + (response.jobs_evaluated ?? 0));
      setSkippedJobs((current) => current + (response.skipped_jobs ?? 0));
      setHasMore(Boolean(response.has_more));
      setNextOffset((response.offset ?? nextOffset) + (response.limit ?? PAGE_SIZE));
    } catch (requestError) {
      if (requestError?.code !== "ERR_CANCELED") {
        setError(getErrorMessage(requestError));
      }
    } finally {
      if (!controller.signal.aborted) {
        loadMoreController.current = null;
        setLoadingMore(false);
      }
    }
  }

  async function handleRefreshMatches() {
    if (!selectedResumeId || refreshing) return;
    setError("");
    setNotice("");
    if (engine === "ai") {
      setRefreshKey((current) => current + 1);
      return;
    }
    setRefreshing(true);
    try {
      const res = await refreshResumeMatches({
        resumeId: Number(selectedResumeId),
      });
      setNotice(
        `Recommendations updated: ${res.matched_count} job(s) scored against your selected resume.`,
      );
      setRefreshKey((current) => current + 1);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setRefreshing(false);
    }
  }

  const selectedResume = resumes.find(
    (resume) => String(resume.id) === selectedResumeId,
  );

  return (
    <>
      <PageHeader
        eyebrow="Automatic resume-based matching"
        title="Jobs Matched to Your Resume"
        description="Deterministic, transparent skill and experience matching derived directly from your uploaded resume — plus optional AI deep analysis."
        action={
          <div className="flex flex-wrap gap-2">
            <Link
              className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl border border-white/[0.08] bg-[#11111a] px-3.5 text-xs font-medium text-slate-300 transition hover:bg-white/[0.04]"
              to="/job-search"
            >
              <Search size={14} />
              Search All Jobs
            </Link>
            <button
              className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl bg-violet-500 px-3.5 text-xs font-semibold text-white transition hover:bg-violet-400 disabled:opacity-50"
              disabled={loading || refreshing || resumeLoading || !selectedResumeId}
              onClick={() => void handleRefreshMatches()}
              type="button"
            >
              {loading || refreshing ? (
                <LoaderCircle className="animate-spin" size={14} />
              ) : (
                <RefreshCw size={14} />
              )}
              Refresh matches
            </button>
          </div>
        }
      />

      {notice && (
        <p
          className="mb-4 flex items-center gap-2 rounded-xl border border-emerald-400/20 bg-emerald-400/[0.05] px-4 py-3 text-xs text-emerald-200"
          role="status"
        >
          <CheckCircle2 size={14} />
          {notice}
        </p>
      )}

      <section className="mb-5 grid gap-3 sm:grid-cols-3" aria-label="Recommendation summary">
        {[
          ["Jobs evaluated", loading ? "…" : jobsEvaluated, "text-violet-200"],
          ["Strong matches (80%+)", loading ? "…" : strongCount, "text-emerald-200"],
          [
            "Best match score",
            loading ? "…" : bestScore === null ? "—" : `${bestScore}%`,
            "text-blue-200",
          ],
        ].map(([label, value, tone]) => (
          <article
            className="rounded-xl border border-white/[0.07] bg-[#11111a] px-4 py-3.5"
            key={label}
          >
            <p className="text-[10px] text-slate-500">{label}</p>
            <p className={`mt-2 text-xl font-semibold ${tone}`}>{value}</p>
          </article>
        ))}
      </section>

      <section className="mb-5 rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 sm:p-5">
        <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_auto_auto] md:items-end">
          <label className="min-w-0">
            <span className="mb-1.5 block text-[11px] font-medium text-slate-300">
              Resume used for matching
            </span>
            <select
              className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 text-xs text-slate-200 outline-none focus:border-violet-400/50"
              disabled={resumeLoading || resumes.length === 0}
              onChange={(event) => {
                setSelectedResumeId(event.target.value);
                setError("");
                setNotice("");
                autoOpenedJob.current = null;
              }}
              value={selectedResumeId}
            >
              <option value="">
                {resumeLoading ? "Loading resumes…" : "Select a resume"}
              </option>
              {resumes.map((resume) => (
                <option key={resume.id} value={resume.id}>
                  {resume.file_name}
                  {resume.is_primary ? " (Primary)" : ""}
                </option>
              ))}
            </select>
          </label>
          <div className="flex rounded-lg border border-white/[0.08] bg-[#0b0b12] p-0.5 text-[11px]">
            <button
              className={`rounded-md px-3 py-1.5 font-medium transition ${
                engine === "deterministic"
                  ? "bg-violet-500 text-white"
                  : "text-slate-400 hover:text-white"
              }`}
              onClick={() => setEngine("deterministic")}
              type="button"
            >
              Smart Match
            </button>
            <button
              className={`inline-flex items-center gap-1 rounded-md px-3 py-1.5 font-medium transition ${
                engine === "ai"
                  ? "bg-violet-500 text-white"
                  : "text-slate-400 hover:text-white"
              }`}
              onClick={() => setEngine("ai")}
              type="button"
            >
              <Sparkles size={12} />
              AI Deep Match
            </button>
          </div>
          <Link
            className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-white/[0.08] px-3 text-xs text-slate-300 hover:bg-white/[0.04]"
            to="/resume-analyzer"
          >
            <FileSearch size={14} />
            Manage Resumes
          </Link>
        </div>

        {selectedResume && profile && engine === "deterministic" && (
          <div className="mt-4 rounded-xl border border-white/[0.06] bg-white/[0.02] p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[11px] font-semibold text-slate-200">
                Extracted profile · {selectedResume.file_name}
              </p>
              <span className="text-[10px] text-slate-500">
                Status: {matchStatus}
                {matchedAt ? ` · Updated ${new Date(matchedAt).toLocaleString()}` : ""}
              </span>
            </div>
            <div className="mt-2.5 flex flex-wrap gap-x-5 gap-y-1.5 text-[10px] text-slate-400">
              {profile.experience_level && (
                <span>Level: {profile.experience_level}</span>
              )}
              {profile.experience_years != null && (
                <span>Experience: ~{profile.experience_years} yrs</span>
              )}
              {profile.education?.length > 0 && (
                <span>Education: {profile.education.join(", ")}</span>
              )}
              {profile.suggested_roles?.length > 0 && (
                <span>Target roles: {profile.suggested_roles.slice(0, 4).join(", ")}</span>
              )}
            </div>
            {profile.technical_skills?.length > 0 ? (
              <div className="mt-2.5 flex flex-wrap gap-1.5">
                {profile.technical_skills.slice(0, 18).map((skill) => (
                  <span
                    className="rounded-md border border-violet-400/20 bg-violet-400/[0.08] px-2 py-0.5 text-[10px] text-violet-200"
                    key={skill}
                  >
                    {skill}
                  </span>
                ))}
              </div>
            ) : (
              <p className="mt-2 text-[10px] text-amber-200">
                No technical skills were detected in this PDF yet. Verify it contains selectable text.
              </p>
            )}
          </div>
        )}
      </section>

      {resumeLoading || loading ? (
        <div className="space-y-3" aria-label="Loading recommendations" role="status">
          {[0, 1, 2].map((item) => (
            <div
              className="h-52 animate-pulse rounded-2xl border border-white/[0.06] bg-[#11111a]"
              key={item}
            />
          ))}
        </div>
      ) : resumeError ? (
        <div className="rounded-2xl border border-rose-400/15 bg-rose-400/[0.05] p-5" role="alert">
          <p className="flex items-start gap-2 text-xs text-rose-200">
            <AlertCircle className="mt-0.5 shrink-0" size={15} />
            {resumeError}
          </p>
          <Link
            className="mt-3 inline-flex items-center gap-2 text-xs text-violet-300 hover:text-violet-200"
            to="/resume-analyzer"
          >
            Open Resume Analyzer
            <ArrowUpRight size={13} />
          </Link>
        </div>
      ) : resumes.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-white/[0.1] bg-[#11111a] px-5 py-12 text-center">
          <FileSearch className="mx-auto text-slate-600" size={25} />
          <h2 className="mt-3 text-sm font-medium text-slate-200">
            Upload a resume to unlock automatic job matching
          </h2>
          <p className="mx-auto mt-2 max-w-md text-xs leading-5 text-slate-500">
            Once uploaded, we extract your skills, experience level, and role focus automatically and score every job against your profile.
          </p>
          <Link
            className="mt-4 inline-flex min-h-10 items-center gap-2 rounded-lg bg-violet-500 px-3.5 text-xs font-semibold text-white hover:bg-violet-400"
            to="/resume-analyzer"
          >
            <FileSearch size={14} />
            Upload a resume
          </Link>
        </div>
      ) : error && recommendations.length === 0 ? (
        <div className="rounded-2xl border border-rose-400/15 bg-rose-400/[0.05] p-5" role="alert">
          <p className="flex items-start gap-2 text-xs text-rose-200">
            <AlertCircle className="mt-0.5 shrink-0" size={15} />
            {error}
          </p>
          <button
            className="mt-3 inline-flex min-h-9 items-center gap-2 rounded-lg border border-rose-300/20 px-3 text-xs text-rose-100 hover:bg-rose-300/10"
            onClick={() => void handleRefreshMatches()}
            type="button"
          >
            <RefreshCw size={13} />
            Retry
          </button>
        </div>
      ) : totalJobs === 0 ? (
        <div className="rounded-2xl border border-dashed border-white/[0.1] bg-[#11111a] px-5 py-12 text-center">
          <BriefcaseBusiness className="mx-auto text-slate-600" size={25} />
          <h2 className="mt-3 text-sm font-medium text-slate-200">
            No saved jobs to match yet
          </h2>
          <p className="mx-auto mt-2 max-w-md text-xs leading-5 text-slate-500">
            Discover real jobs in Job Search or save a role description, and we’ll automatically rank them against your resume here.
          </p>
          <Link
            className="mt-4 inline-flex min-h-10 items-center gap-2 rounded-lg bg-violet-500 px-3.5 text-xs font-semibold text-white hover:bg-violet-400"
            to="/job-search"
          >
            <BriefcaseBusiness size={14} />
            Open Job Search
          </Link>
        </div>
      ) : (
        <>
          <section
            aria-label="Filter and sort recommendations"
            className="mb-4 grid gap-2 rounded-2xl border border-white/[0.07] bg-[#11111a] p-3 sm:grid-cols-2 lg:grid-cols-4"
          >
            <label className="flex min-h-10 min-w-0 items-center gap-2 rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5">
              <Search aria-hidden="true" className="shrink-0 text-slate-500" size={14} />
              <span className="sr-only">Search jobs by title or company</span>
              <input
                className="min-w-0 flex-1 bg-transparent text-[11px] text-slate-200 outline-none placeholder:text-slate-600"
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Role, title, or company"
                value={search}
              />
            </label>
            <label>
              <span className="sr-only">Minimum match score</span>
              <select
                className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-[11px] text-slate-300 outline-none"
                onChange={(event) => setMinScore(event.target.value)}
                value={minScore}
              >
                <option value="0">Any match score</option>
                <option value="40">40%+ match</option>
                <option value="60">60%+ (Good & Strong)</option>
                <option value="80">80%+ (Strong only)</option>
              </select>
            </label>
            <label>
              <span className="sr-only">Filter by location</span>
              <select
                className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-[11px] text-slate-300 outline-none"
                onChange={(event) => setLocationFilter(event.target.value)}
                value={locationFilter}
              >
                <option value="">All locations</option>
                {availableLocations.map((location) => (
                  <option key={location} value={location}>
                    {location}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span className="sr-only">Sort recommendations</span>
              <select
                className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-[11px] text-slate-300 outline-none"
                onChange={(event) => setSortBy(event.target.value)}
                value={sortBy}
              >
                <option value="match">Sort: Highest match</option>
                <option value="alphabetical">Sort: Alphabetical</option>
              </select>
            </label>
            <input
              aria-label="Filter by skill"
              className="min-h-9 rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-[11px] text-slate-200 outline-none placeholder:text-slate-600"
              onChange={(event) => setSkillFilter(event.target.value)}
              placeholder="Filter by skill (e.g. Python)"
              value={skillFilter}
            />
            <input
              aria-label="Filter by experience"
              className="min-h-9 rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-[11px] text-slate-200 outline-none placeholder:text-slate-600"
              onChange={(event) => setExperienceFilter(event.target.value)}
              placeholder="Experience (e.g. Entry-level)"
              value={experienceFilter}
            />
            <select
              aria-label="Filter by employment type"
              className="min-h-9 rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-[11px] text-slate-300 outline-none"
              onChange={(event) => setEmploymentFilter(event.target.value)}
              value={employmentFilter}
            >
              <option value="">All employment types</option>
              <option value="full_time">Full-time</option>
              <option value="part_time">Part-time</option>
              <option value="internship">Internship</option>
              <option value="contract">Contract</option>
            </select>
            <button
              className="min-h-9 rounded-lg border border-white/[0.08] px-2.5 text-[11px] text-slate-400 hover:bg-white/[0.04] hover:text-white"
              onClick={() => {
                setSearch("");
                setMinScore("0");
                setLocationFilter("");
                setExperienceFilter("");
                setSkillFilter("");
                setEmploymentFilter("");
              }}
              type="button"
            >
              Clear filters
            </button>
          </section>

          {error && (
            <p className="mb-3 text-xs text-rose-300" role="alert">
              {error}
            </p>
          )}

          {visibleRecommendations.length ? (
            <section aria-label="Personalized job recommendations" className="space-y-3">
              {visibleRecommendations.map((job) => {
                const salary = formatSalary(job);
                return (
                  <article
                    className="min-w-0 rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 sm:p-5"
                    key={job.job_id}
                  >
                    <div className="flex min-w-0 items-start gap-3 sm:gap-4">
                      <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-violet-400/10 text-violet-300">
                        <BriefcaseBusiness size={17} />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
                          <div className="min-w-0">
                            <h2 className="break-words text-sm font-semibold text-slate-100">
                              {job.title}
                            </h2>
                            <p className="mt-1 break-words text-xs text-slate-400">
                              {job.company}
                            </p>
                            <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[10px] text-slate-500">
                              {job.location && (
                                <span className="inline-flex items-center gap-1">
                                  <MapPin size={11} /> {job.location}
                                </span>
                              )}
                              {job.experience_level && (
                                <span>{job.experience_level}</span>
                              )}
                              {job.employment_type && (
                                <span>{job.employment_type.replace("_", " ")}</span>
                              )}
                              {salary && <span>{salary}</span>}
                              <span>{categoryFor(job.match_score)}</span>
                            </div>
                          </div>
                          <ScoreRing value={job.match_score} />
                        </div>

                        <p className="mt-3 text-xs leading-5 text-slate-300">
                          {job.explanation}
                        </p>

                        <BreakdownBars breakdown={job.breakdown} />

                        <div className="mt-4 grid gap-4 sm:grid-cols-2">
                          <SkillList
                            skills={job.matching_skills}
                            title="Matching skills"
                            tone="match"
                          />
                          <SkillList
                            note="Not detected in the uploaded resume text."
                            skills={job.missing_skills}
                            title="Missing / undetected skills"
                            tone="missing"
                          />
                        </div>

                        {job.learning_suggestions?.length > 0 && (
                          <div className="mt-4 rounded-xl border border-amber-300/10 bg-amber-300/[0.03] p-3">
                            <h3 className="flex items-center gap-2 text-[11px] font-semibold text-amber-100/90">
                              <BookOpenCheck size={13} />
                              Next steps to strengthen your match
                            </h3>
                            <ul className="mt-2 space-y-1.5">
                              {job.learning_suggestions.map((suggestion, index) => (
                                <li
                                  className="text-[10px] leading-4 text-slate-400"
                                  key={`${job.job_id}-learning-${index}`}
                                >
                                  {suggestion}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}

                        <div className="mt-4 flex flex-wrap items-center gap-2">
                          <button
                            aria-expanded={detailsId === job.job_id}
                            className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-violet-500 px-3 text-[11px] font-semibold text-white hover:bg-violet-400"
                            onClick={() => void openDetails(job.job_id)}
                            type="button"
                          >
                            <FileSearch size={13} />
                            {detailsId === job.job_id ? "Hide details" : "View details"}
                          </button>
                          <Link
                            className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-white/[0.08] px-3 text-[11px] text-slate-300 hover:bg-white/[0.04]"
                            to="/applications"
                          >
                            <Target size={13} />
                            Tracker: {job.application_status}
                          </Link>
                          {job.job_url && (
                            <a
                              className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-white/[0.08] px-3 text-[11px] text-slate-400 hover:text-white"
                              href={job.job_url}
                              rel="noreferrer"
                              target="_blank"
                            >
                              Original listing <ExternalLink size={12} />
                            </a>
                          )}
                        </div>

                        {detailsId === job.job_id && (
                          <JobDetails
                            details={details}
                            error={detailsError}
                            loading={detailsLoading}
                            onClose={() => {
                              setDetailsId(null);
                              setDetails(null);
                            }}
                            onRetry={() => void loadDetails(job.job_id)}
                          />
                        )}
                      </div>
                    </div>
                  </article>
                );
              })}
            </section>
          ) : recommendations.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-white/[0.1] bg-[#11111a] px-5 py-12 text-center">
              <Sparkles className="mx-auto text-slate-600" size={24} />
              <h2 className="mt-3 text-sm font-medium text-slate-200">
                No recommendations were produced
              </h2>
              <p className="mx-auto mt-2 max-w-lg text-xs leading-5 text-slate-500">
                {skippedJobs
                  ? `${skippedJobs} job description(s) were empty or invalid and skipped.`
                  : "There are no eligible saved jobs to evaluate for this resume."}
              </p>
              <button
                className="mt-4 inline-flex min-h-9 items-center gap-2 rounded-lg border border-white/[0.08] px-3 text-xs text-slate-300 hover:bg-white/[0.04]"
                onClick={() => void handleRefreshMatches()}
                type="button"
              >
                <RefreshCw size={13} />
                Retry
              </button>
            </div>
          ) : (
            <div className="rounded-xl border border-white/[0.07] bg-[#11111a] px-4 py-8 text-center text-xs text-slate-500">
              No loaded jobs match these filters. Clear or adjust filters to view more.
            </div>
          )}

          {hasMore && (
            <div className="mt-5 flex flex-col items-center gap-2">
              <button
                className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-white/[0.08] bg-[#11111a] px-4 text-xs font-medium text-slate-300 hover:bg-white/[0.04] disabled:opacity-50"
                disabled={loadingMore}
                onClick={() => void loadMore()}
                type="button"
              >
                {loadingMore && (
                  <LoaderCircle className="animate-spin" size={14} />
                )}
                {loadingMore ? "Loading more…" : "Load more matches"}
              </button>
            </div>
          )}
        </>
      )}
    </>
  );
}
