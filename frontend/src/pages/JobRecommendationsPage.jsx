import {
  AlertCircle,
  ArrowUpRight,
  BookOpenCheck,
  BriefcaseBusiness,
  ChevronDown,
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
import { getJobById, getRecommendations } from "../services/jobService.js";
import { getResumes } from "../services/resumeService.js";

const PAGE_SIZE = 3;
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
  if (status === 503) return "The database is temporarily unavailable.";
  if (status >= 500) return "The server could not complete this request.";
  if (error?.response) return "The request could not be completed.";
  return "Could not reach the server. Check your connection and try again.";
}

function categoryFor(score) {
  if (score >= STRONG_MATCH_MIN) return "Strong matches";
  if (score >= GOOD_MATCH_MIN) return "Good matches";
  return "Other matches";
}

function ScoreRing({ value }) {
  return (
    <div
      aria-label={`${value}% match`}
      className="flex size-14 shrink-0 items-center justify-center rounded-full"
      role="img"
      style={{
        background: `conic-gradient(#a78bfa ${value * 3.6}deg, #ffffff14 0deg)`,
      }}
    >
      <span className="flex size-11 items-center justify-center rounded-full bg-[#11111a] text-xs font-semibold text-violet-200">
        {value}%
      </span>
    </div>
  );
}

function SkillList({ title, skills, note }) {
  return (
    <div className="min-w-0">
      <h3 className="text-[11px] font-semibold text-slate-300">{title}</h3>
      {note && <p className="mt-1 text-[10px] leading-4 text-slate-600">{note}</p>}
      {skills?.length ? (
        <ul className="mt-2 flex flex-wrap gap-1.5">
          {skills.map((skill, index) => (
            <li
              className="max-w-full break-words rounded-md border border-white/[0.06] bg-white/[0.03] px-2 py-1 text-[10px] text-slate-300"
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
        Loading saved job details…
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
  const [resumes, setResumes] = useState([]);
  const [selectedResumeId, setSelectedResumeId] = useState("");
  const [resumeLoading, setResumeLoading] = useState(true);
  const [resumeError, setResumeError] = useState("");
  const [recommendations, setRecommendations] = useState([]);
  const [totalJobs, setTotalJobs] = useState(0);
  const [jobsEvaluated, setJobsEvaluated] = useState(0);
  const [skippedJobs, setSkippedJobs] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [nextOffset, setNextOffset] = useState(0);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("All recommendations");
  const [locationFilter, setLocationFilter] = useState("");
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
        setResumes(items);
        setSelectedResumeId((current) => {
          if (items.some((resume) => String(resume.id) === current)) {
            return current;
          }
          const primary = items.find((resume) => resume.is_primary);
          return primary ? String(primary.id) : items.length ? String(items[0].id) : "";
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
    setRecommendations([]);
    setTotalJobs(0);
    setJobsEvaluated(0);
    setSkippedJobs(0);
    setHasMore(false);
    setNextOffset(0);
    setDetailsId(null);
    setDetails(null);

    getRecommendations({
      userId: user?.id,
      resumeId: Number(selectedResumeId),
      limit: PAGE_SIZE,
      offset: 0,
      signal: controller.signal,
      forceRefresh: refreshKey > 0,
    })
      .then((response) => {
        setRecommendations(response.recommendations);
        setTotalJobs(response.total_jobs);
        setJobsEvaluated(response.jobs_evaluated);
        setSkippedJobs(response.skipped_jobs);
        setHasMore(response.has_more);
        setNextOffset(response.offset + PAGE_SIZE);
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
  }, [refreshKey, selectedResumeId, user?.id]);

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

  const openDetails = useCallback(async (jobId) => {
    if (detailsId === jobId) {
      setDetailsId(null);
      setDetails(null);
      setDetailsError("");
      return;
    }
    await loadDetails(jobId);
  }, [detailsId, loadDetails]);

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
      [...new Set(recommendations.map((job) => job.location).filter(Boolean))]
        .sort((a, b) => a.localeCompare(b)),
    [recommendations],
  );

  const visibleRecommendations = useMemo(() => {
    const normalized = search.trim().toLocaleLowerCase();
    return recommendations
      .filter((job) => {
        const matchesSearch = `${job.title} ${job.company}`
          .toLocaleLowerCase()
          .includes(normalized);
        const matchesCategory =
          category === "All recommendations" ||
          categoryFor(job.match_score) === category;
        const matchesLocation =
          locationFilter === "" ||
          job.location === locationFilter;
        return matchesSearch && matchesCategory && matchesLocation;
      })
      .sort((a, b) =>
        sortBy === "alphabetical"
          ? a.title.localeCompare(b.title) || a.company.localeCompare(b.company)
          : b.match_score - a.match_score ||
            a.title.localeCompare(b.title) ||
            a.job_id - b.job_id,
      );
  }, [category, locationFilter, recommendations, search, sortBy]);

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
      const response = await getRecommendations({
        userId: user?.id,
        resumeId: Number(selectedResumeId),
        limit: PAGE_SIZE,
        offset: nextOffset,
        signal: controller.signal,
      });
      setRecommendations((current) => [
        ...current,
        ...response.recommendations.filter(
          (item) => !current.some((existing) => existing.job_id === item.job_id),
        ),
      ]);
      setJobsEvaluated((current) => current + response.jobs_evaluated);
      setSkippedJobs((current) => current + response.skipped_jobs);
      setHasMore(response.has_more);
      setNextOffset(response.offset + PAGE_SIZE);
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

  function refreshRecommendations() {
    setError("");
    setRefreshKey((current) => current + 1);
  }

  const selectedResume = resumes.find(
    (resume) => String(resume.id) === selectedResumeId,
  );

  return (
    <>
      <PageHeader
        eyebrow="Personalized matching"
        title="Recommended Jobs"
        description="Compare your resume with saved job descriptions using the same evidence-based match assessment as Job Search."
        action={
          <button
            className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl border border-white/[0.08] bg-[#11111a] px-3.5 text-xs font-medium text-slate-300 transition hover:bg-white/[0.04] disabled:opacity-50"
            disabled={loading || loadingMore || resumeLoading || !selectedResumeId}
            onClick={refreshRecommendations}
            type="button"
          >
            {loading ? (
              <LoaderCircle className="animate-spin" size={14} />
            ) : (
              <RefreshCw size={14} />
            )}
            Refresh recommendations
          </button>
        }
      />

      <section className="mb-5 grid gap-3 sm:grid-cols-3" aria-label="Recommendation summary">
        {[
          ["Jobs evaluated", loading ? "…" : jobsEvaluated, "text-violet-200"],
          ["Strong matches (80%+)", loading ? "…" : strongCount, "text-emerald-200"],
          ["Best evaluated match", loading ? "…" : bestScore === null ? "—" : `${bestScore}%`, "text-blue-200"],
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
        <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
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
                </option>
              ))}
            </select>
          </label>
          <Link
            className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-white/[0.08] px-3 text-xs text-slate-300 hover:bg-white/[0.04]"
            to="/resume-analyzer"
          >
            <FileSearch size={14} />
            Resume Analyzer
          </Link>
        </div>
        {selectedResume && (
          <p className="mt-2 text-[10px] leading-4 text-slate-600">
            Matching uses extracted text from {selectedResume.file_name}. A
            separately saved resume analysis is not required.
          </p>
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
            Upload a resume to get recommendations
          </h2>
          <p className="mx-auto mt-2 max-w-md text-xs leading-5 text-slate-500">
            We compare extracted resume text with saved jobs. Your resume text is
            processed by the backend and is not stored in browser storage.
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
            onClick={refreshRecommendations}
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
            No saved jobs to compare
          </h2>
          <p className="mx-auto mt-2 max-w-md text-xs leading-5 text-slate-500">
            Save a job description in Job Search or use the permitted job
            discovery workflow, then return to get a resume match.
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
                placeholder="Search title or company"
                value={search}
              />
            </label>
            <label>
              <span className="sr-only">Match category</span>
              <select
                className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-[11px] text-slate-300 outline-none"
                onChange={(event) => setCategory(event.target.value)}
                value={category}
              >
                {[
                  "All recommendations",
                  "Strong matches",
                  "Good matches",
                  "Other matches",
                ].map((item) => (
                  <option key={item}>{item}</option>
                ))}
              </select>
            </label>
            <label>
              <span className="sr-only">Filter by available location</span>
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
          </section>
          {error && (
            <p className="mb-3 text-xs text-rose-300" role="alert">
              {error}
            </p>
          )}

          <p className="mb-3 text-[10px] leading-4 text-slate-500">
            Match categories: strong {STRONG_MATCH_MIN}% and above, good{" "}
            {GOOD_MATCH_MIN}–{STRONG_MATCH_MIN - 1}%, other below{" "}
            {GOOD_MATCH_MIN}%. These filters do not alter the backend score.
            Match scores rank only the jobs evaluated so far.
          </p>

          {visibleRecommendations.length ? (
            <section aria-label="Personalized job recommendations" className="space-y-3">
              {visibleRecommendations.map((job) => (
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
                            <span>{categoryFor(job.match_score)}</span>
                          </div>
                        </div>
                        <ScoreRing value={job.match_score} />
                      </div>

                      <p className="mt-3 text-xs leading-5 text-slate-400">
                        {job.explanation}
                      </p>
                      <div className="mt-4 grid gap-4 sm:grid-cols-2">
                        <SkillList
                          skills={job.matching_skills}
                          title="Matching skills"
                        />
                        <SkillList
                          note="Not detected in the available resume data; this does not prove the skill is absent."
                          skills={job.missing_skills}
                          title="Job skills not detected"
                        />
                      </div>
                      <p className="mt-3 text-[11px] text-slate-400">
                        Experience relevance:{" "}
                        <span className="font-medium text-slate-200">
                          {job.experience_relevance}/100
                        </span>
                      </p>
                      <div className="mt-4">
                        <SkillList
                          skills={job.relevant_experience}
                          title="Relevant experience cited"
                        />
                      </div>
                      {(job.strengths?.length > 0 ||
                        job.weaknesses?.length > 0) && (
                        <div className="mt-4 grid gap-4 sm:grid-cols-2">
                          <SkillList
                            skills={job.strengths}
                            title="Assessment strengths"
                          />
                          <SkillList
                            skills={job.weaknesses}
                            title="Areas to review"
                          />
                        </div>
                      )}

                      {job.learning_suggestions?.length > 0 && (
                        <div className="mt-4 rounded-xl border border-amber-300/10 bg-amber-300/[0.03] p-3">
                          <h3 className="flex items-center gap-2 text-[11px] font-semibold text-amber-100/90">
                            <BookOpenCheck size={13} />
                            Optional learning ideas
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
              ))}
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
                onClick={refreshRecommendations}
                type="button"
              >
                <RefreshCw size={13} />
                Retry
              </button>
            </div>
          ) : (
            <div className="rounded-xl border border-white/[0.07] bg-[#11111a] px-4 py-8 text-center text-xs text-slate-500">
              No loaded jobs match these filters. Change the filters or load the next page.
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
                {loadingMore ? (
                  <LoaderCircle className="animate-spin" size={14} />
                ) : (
                  <ChevronDown size={14} />
                )}
                {loadingMore ? "Evaluating next jobs…" : "Evaluate next jobs"}
              </button>
              <p className="text-[10px] text-slate-600">
                {jobsEvaluated} evaluated from {totalJobs} saved jobs
              </p>
              {error && <p className="text-xs text-rose-300" role="alert">{error}</p>}
            </div>
          )}

          <p className="mt-5 text-[10px] leading-4 text-slate-600">
            Each score is calculated by the backend using 70% required-skill
            coverage and 30% experience relevance. These recommendations use
            only your saved jobs and are not job applications.
          </p>
        </>
      )}
    </>
  );
}
