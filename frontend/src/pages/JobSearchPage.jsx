import {
  AlertCircle,
  ArrowUpRight,
  BriefcaseBusiness,
  CheckCircle2,
  ChevronDown,
  ExternalLink,
  FileText,
  LoaderCircle,
  MapPin,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import PageHeader from "../components/PageHeader.jsx";
import JobDiscoveryPanel from "../components/jobs/JobDiscoveryPanel.jsx";
import { getResumes } from "../services/resumeService.js";
import {
  APPLICATION_STATUSES,
  createJob,
  deleteJob,
  getJobById,
  matchJobToResume,
  updateJobStatus,
} from "../services/jobService.js";
import {
  getDiscoverySavedJobs,
  updateDiscoverySavedJob,
} from "../services/jobDiscoveryService.js";

function getErrorMessage(error, action) {
  const status = error?.response?.status;
  const code =
    error?.response?.data?.error?.code ||
    error?.response?.data?.detail?.code;
  if (status === 401) return "Your session expired. Sign in again to continue.";
  if (status === 403) return "You don’t have permission to access this item.";
  if (status === 404) return "This item could not be found. Refresh and retry.";
  if (status === 422) {
    if (code === "empty_resume_text") {
      return "This resume has no extractable text and cannot be matched.";
    }
    return "Some information is invalid. Review the fields and try again.";
  }
  if (status === 429) return "The AI service is rate limited. Try again shortly.";
  if (status === 502) return "The AI service could not complete the request.";
  if (status >= 500) return "The server could not complete this request.";
  if (error?.response) return "The request could not be completed.";
  return `Could not ${action}. Check your connection and try again.`;
}

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Date unavailable" : date.toLocaleDateString();
}

function StatusSelect({ value, disabled, onChange, id }) {
  return (
    <label className="flex items-center gap-2 text-[11px] text-slate-400">
      <span>Status</span>
      <span className="relative">
        <select
          aria-label="Application status"
          className="min-h-9 max-w-36 appearance-none rounded-lg border border-white/[0.08] bg-[#171722] py-2 pl-2.5 pr-8 text-[11px] text-slate-200 outline-none focus:border-violet-400/50 disabled:opacity-50"
          disabled={disabled}
          id={id}
          onChange={onChange}
          value={value}
        >
          {APPLICATION_STATUSES.map((status) => (
            <option key={status} value={status}>
              {status}
            </option>
          ))}
        </select>
        <ChevronDown
          aria-hidden="true"
          className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-slate-500"
          size={13}
        />
      </span>
    </label>
  );
}

function JobForm({ onCancel, onCreate, submitting, error }) {
  const [values, setValues] = useState({
    title: "",
    company: "",
    location: "",
    description: "",
    job_url: "",
  });
  const [validationError, setValidationError] = useState("");

  function updateField(event) {
    setValues((current) => ({ ...current, [event.target.name]: event.target.value }));
    setValidationError("");
  }

  function submit(event) {
    event.preventDefault();
    const title = values.title.trim();
    const company = values.company.trim();
    const description = values.description.trim();
    const jobUrl = values.job_url.trim();
    if (!title || !company || !description) {
      setValidationError("Job title, company, and description are required.");
      return;
    }
    if (jobUrl) {
      try {
        const parsed = new URL(jobUrl);
        if (!["http:", "https:"].includes(parsed.protocol)) throw new Error();
      } catch {
        setValidationError("Enter a valid HTTP or HTTPS job URL.");
        return;
      }
    }
    onCreate({
      title,
      company,
      location: values.location.trim() || null,
      description,
      job_url: jobUrl || null,
    });
  }

  return (
    <form
      className="mb-5 rounded-2xl border border-violet-400/20 bg-[#11111a] p-4 sm:p-5"
      onSubmit={submit}
    >
      <div className="mb-4 flex items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">Save a job</h2>
          <p className="mt-1 text-[11px] text-slate-500">
            Saving a job also creates its initial Saved tracker entry.
          </p>
        </div>
        <button
          aria-label="Close job form"
          className="rounded-lg p-2 text-slate-500 hover:bg-white/[0.05] hover:text-white"
          onClick={onCancel}
          type="button"
        >
          <X size={15} />
        </button>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {[
          ["title", "Job title", true],
          ["company", "Company", true],
          ["location", "Location (optional)", false],
          ["job_url", "Job URL (optional)", false],
        ].map(([name, label, required]) => (
          <label className="space-y-1.5" key={name}>
            <span className="text-[11px] text-slate-400">{label}</span>
            <input
              className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 text-xs text-slate-200 outline-none placeholder:text-slate-600 focus:border-violet-400/50"
              maxLength={name === "job_url" ? 2048 : 255}
              name={name}
              onChange={updateField}
              required={required}
              type={name === "job_url" ? "url" : "text"}
              value={values[name]}
            />
          </label>
        ))}
        <label className="space-y-1.5 sm:col-span-2">
          <span className="text-[11px] text-slate-400">Job description</span>
          <textarea
            className="min-h-32 w-full resize-y rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 py-2.5 text-xs leading-5 text-slate-200 outline-none placeholder:text-slate-600 focus:border-violet-400/50"
            name="description"
            onChange={updateField}
            required
            value={values.description}
          />
        </label>
      </div>
      {(validationError || error) && (
        <p className="mt-3 text-xs text-rose-300" role="alert">
          {validationError || error}
        </p>
      )}
      <div className="mt-4 flex justify-end gap-2">
        <button
          className="min-h-10 rounded-lg border border-white/[0.08] px-3 text-xs text-slate-300 hover:bg-white/[0.04]"
          onClick={onCancel}
          type="button"
        >
          Cancel
        </button>
        <button
          className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-violet-500 px-4 text-xs font-semibold text-white hover:bg-violet-400 disabled:opacity-50"
          disabled={submitting}
          type="submit"
        >
          {submitting && <LoaderCircle className="animate-spin" size={14} />}
          Save job
        </button>
      </div>
    </form>
  );
}

function MatchResults({ result }) {
  if (!result) return null;
  const groups = [
    ["Matching skills", result.matching_skills],
    ["Missing skills", result.missing_skills],
    ["Relevant experience", result.relevant_experience],
    ["Strengths", result.strengths],
    ["Weaknesses", result.weaknesses],
    ["Recommendations", result.recommendations],
  ];
  return (
    <section
      aria-label="Resume match results"
      className="mt-5 rounded-xl border border-violet-400/20 bg-violet-400/[0.04] p-4"
    >
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-wider text-violet-300">
            Backend assessment
          </p>
          <h3 className="mt-1 text-sm font-semibold text-white">
            {result.match_score}% match
          </h3>
        </div>
        <p className="max-w-lg text-right text-[10px] leading-4 text-slate-500">
          {result.score_method}
        </p>
      </div>
      <p className="mt-2 text-xs text-slate-300">
        Experience relevance: {result.experience_relevance}/100
      </p>
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        {groups.map(([label, items]) => (
          <div key={label}>
            <h4 className="text-[11px] font-medium text-slate-300">{label}</h4>
            {Array.isArray(items) && items.length ? (
              <ul className="mt-2 space-y-1.5">
                {items.map((item, index) => (
                  <li
                    className="text-[11px] leading-5 text-slate-400"
                    key={`${label}-${index}`}
                  >
                    • {item}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-[11px] text-slate-600">None returned.</p>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

export default function JobSearchPage() {
  const [activeTab, setActiveTab] = useState("discover");
  const [showArchived, setShowArchived] = useState(false);
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState("");
  const [query, setQuery] = useState("");
  const [locationFilter, setLocationFilter] = useState("All locations");
  const [experienceFilter, setExperienceFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("All");
  const [showForm, setShowForm] = useState(false);
  const [createError, setCreateError] = useState("");
  const [creating, setCreating] = useState(false);
  const [selectedJobId, setSelectedJobId] = useState(null);
  const [jobDetails, setJobDetails] = useState(null);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [resumes, setResumes] = useState([]);
  const [resumesLoaded, setResumesLoaded] = useState(false);
  const [resumesLoading, setResumesLoading] = useState(false);
  const [resumeError, setResumeError] = useState("");
  const [selectedResumeId, setSelectedResumeId] = useState("");
  const [matching, setMatching] = useState(false);
  const [matchError, setMatchError] = useState("");
  const [matchResult, setMatchResult] = useState(null);
  const [statusUpdatingId, setStatusUpdatingId] = useState(null);
  const [deletingId, setDeletingId] = useState(null);
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [notesDraft, setNotesDraft] = useState("");
  const [deadlineDraft, setDeadlineDraft] = useState("");
  const [metadataSaving, setMetadataSaving] = useState(false);

  const refreshJobs = useCallback(async (signal) => {
    setLoading(true);
    setListError("");
    try {
      const response = await getDiscoverySavedJobs({
        archived: showArchived,
        signal,
      });
      setJobs(response.jobs);
    } catch (error) {
      if (error?.code !== "ERR_CANCELED") {
        setListError(getErrorMessage(error, "load saved jobs"));
      }
    } finally {
      setLoading(false);
    }
  }, [showArchived]);

  const handleDiscoveredJobSaved = useCallback(async () => {
    await refreshJobs();
    setActiveTab("saved");
  }, [refreshJobs]);

  useEffect(() => {
    const controller = new AbortController();
    void refreshJobs(controller.signal);
    return () => controller.abort();
  }, [refreshJobs]);

  const locations = useMemo(
    () =>
      [...new Set(jobs.map((job) => job.location).filter(Boolean))].sort(
        (a, b) => a.localeCompare(b),
      ),
    [jobs],
  );

  const visibleJobs = useMemo(() => {
    const normalizedQuery = query.trim().toLocaleLowerCase();
    const normalizedExperience = experienceFilter.trim().toLocaleLowerCase();
    return jobs.filter((job) => {
      const searchable = [
        job.title,
        job.company,
        job.location,
        job.description,
      ]
        .filter(Boolean)
        .join(" ")
        .toLocaleLowerCase();
      return (
        (!normalizedQuery || searchable.includes(normalizedQuery)) &&
        (!normalizedExperience ||
          (job.description || "")
            .toLocaleLowerCase()
            .includes(normalizedExperience)) &&
        (locationFilter === "All locations" ||
          job.location === locationFilter) &&
        (statusFilter === "All" || job.application_status === statusFilter)
      );
    });
  }, [experienceFilter, jobs, locationFilter, query, statusFilter]);

  async function loadJobDetails(jobId) {
    setJobDetails(null);
    setDetailError("");
    setDetailsLoading(true);
    try {
      const detail = await getJobById(jobId);
      setJobDetails(detail);
      setNotesDraft(detail.notes || "");
      setDeadlineDraft(
        detail.application_deadline
          ? new Date(detail.application_deadline).toISOString().slice(0, 10)
          : "",
      );
    } catch (error) {
      setDetailError(getErrorMessage(error, "load job details"));
    } finally {
      setDetailsLoading(false);
    }
  }

  async function handleOpenDetails(jobId) {
    if (selectedJobId === jobId) {
      setSelectedJobId(null);
      setJobDetails(null);
      setMatchResult(null);
      return;
    }
    setSelectedJobId(jobId);
    setActionError("");
    setMatchError("");
    setMatchResult(null);
    setSelectedResumeId("");
    await loadJobDetails(jobId);
  }

  async function handleCreate(payload) {
    if (creating) return;
    setCreating(true);
    setCreateError("");
    setNotice("");
    try {
      const saved = await createJob(payload);
      await refreshJobs();
      setShowForm(false);
      setNotice(`${saved.title} at ${saved.company} was saved to your tracker.`);
      await handleOpenDetails(saved.id);
    } catch (error) {
      setCreateError(getErrorMessage(error, "save this job"));
    } finally {
      setCreating(false);
    }
  }

  async function handleStatusChange(job, nextStatus) {
    if (statusUpdatingId !== null || job.application_status === nextStatus) return;
    setStatusUpdatingId(job.id);
    setActionError("");
    try {
      const updated = await updateJobStatus(job.id, nextStatus);
      setJobs((current) =>
        current.map((item) =>
          item.id === job.id
            ? {
                ...item,
                application_status: updated.application_status,
                has_application: updated.has_application,
              }
            : item,
        ),
      );
      setJobDetails((current) =>
        current?.id === job.id
          ? {
              ...current,
              application_status: updated.application_status,
              has_application: updated.has_application,
            }
          : current,
      );
      setNotice(`Tracker status updated to ${updated.application_status}.`);
    } catch (error) {
      setActionError(getErrorMessage(error, "update status"));
    } finally {
      setStatusUpdatingId(null);
    }
  }

  async function handleSaveJobMetadata(patch) {
    if (!selectedJobId || metadataSaving) return;
    setMetadataSaving(true);
    setActionError("");
    try {
      const updated = await updateDiscoverySavedJob(selectedJobId, patch);
      setJobDetails(updated);
      setJobs((current) => {
        const remaining = current.filter((job) => job.id !== updated.id);
        if (Boolean(updated.is_archived) !== showArchived) return remaining;
        return [
          {
            ...updated,
            application_status: updated.application_status,
          },
          ...remaining,
        ];
      });
      setNotesDraft(updated.notes || "");
      setDeadlineDraft(
        updated.application_deadline
          ? new Date(updated.application_deadline).toISOString().slice(0, 10)
          : "",
      );
      setNotice("Saved job details updated.");
    } catch (error) {
      setActionError(getErrorMessage(error, "update saved job details"));
    } finally {
      setMetadataSaving(false);
    }
  }

  async function handleDelete(job) {
    if (deletingId !== null) return;
    if (!window.confirm(`Delete "${job.title}" at ${job.company}?`)) return;
    setDeletingId(job.id);
    setActionError("");
    try {
      await deleteJob(job.id);
      setJobs((current) => current.filter((item) => item.id !== job.id));
      if (selectedJobId === job.id) {
        setSelectedJobId(null);
        setJobDetails(null);
        setMatchResult(null);
      }
      setNotice("Saved job and its tracker entry were deleted.");
    } catch (error) {
      setActionError(getErrorMessage(error, "delete this job"));
    } finally {
      setDeletingId(null);
    }
  }

  async function handleLoadResumes() {
    if (resumesLoaded || resumesLoading) return;
    setResumesLoading(true);
    setResumeError("");
    try {
      const items = await getResumes();
      setResumes(items);
      setSelectedResumeId((current) => {
        if (items.some((resume) => String(resume.id) === current)) return current;
        const primary = items.find((resume) => resume.is_primary);
        return primary ? String(primary.id) : items.length ? String(items[0].id) : "";
      });
      setResumesLoaded(true);
    } catch (error) {
      setResumeError(getErrorMessage(error, "load resumes"));
    } finally {
      setResumesLoading(false);
    }
  }

  async function handleMatch() {
    if (!selectedJobId || !selectedResumeId || matching) return;
    setMatching(true);
    setMatchError("");
    setMatchResult(null);
    try {
      const result = await matchJobToResume(
        selectedJobId,
        Number(selectedResumeId),
      );
      if (
        result.job_id !== selectedJobId ||
        result.resume_id !== Number(selectedResumeId) ||
        typeof result.match_score !== "number"
      ) {
        throw new Error("Unexpected match response.");
      }
      setMatchResult(result);
    } catch (error) {
      setMatchError(
        error?.message === "Unexpected match response."
          ? "The server returned an unexpected match result. Please retry."
          : getErrorMessage(error, "match this resume"),
      );
    } finally {
      setMatching(false);
    }
  }

  return (
    <>
      <PageHeader
        eyebrow="Discover and manage opportunities"
        title="Job Search"
        description="Search configured public job boards, open external platform searches, and manage saved opportunities."
        action={activeTab === "saved" ? (
          <button
            className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl bg-violet-500 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-violet-400"
            onClick={() => {
              setShowForm((current) => !current);
              setCreateError("");
            }}
            type="button"
          >
            <Plus size={15} />
            Save a job
          </button>
        ) : null}
      />

      {notice && (
        <div
          className="mb-4 flex items-start justify-between gap-3 rounded-xl border border-emerald-400/15 bg-emerald-400/[0.05] px-3.5 py-3 text-xs text-emerald-200"
          role="status"
        >
          <span className="flex items-center gap-2">
            <CheckCircle2 size={15} />
            {notice}
          </span>
          <button
            aria-label="Dismiss notification"
            className="text-emerald-100/70 hover:text-white"
            onClick={() => setNotice("")}
            type="button"
          >
            <X size={14} />
          </button>
        </div>
      )}

      <JobDiscoveryPanel
        activeTab={activeTab}
        onJobSaved={handleDiscoveredJobSaved}
        onTabChange={setActiveTab}
      />

      {activeTab === "saved" && (
      <div>
      {showForm && (
        <JobForm
          error={createError}
          onCancel={() => setShowForm(false)}
          onCreate={handleCreate}
          submitting={creating}
        />
      )}

      <section
        aria-label="Search and filter jobs"
        className="mb-5 rounded-2xl border border-white/[0.07] bg-[#11111a] p-3.5 sm:p-4"
      >
        <label className="flex min-h-11 items-center gap-2.5 rounded-xl border border-white/[0.08] bg-[#0b0b12] px-3.5">
          <Search aria-hidden="true" className="shrink-0 text-slate-500" size={16} />
          <span className="sr-only">Search jobs by title, company, or description</span>
          <input
            className="w-full min-w-0 bg-transparent text-xs text-slate-200 outline-none placeholder:text-slate-600"
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search title, company, skills, or description..."
            type="search"
            value={query}
          />
        </label>
        <div className="mt-3 grid gap-2 sm:grid-cols-3">
          <label className="min-w-0">
            <span className="mb-1.5 block text-[10px] text-slate-500">Location</span>
            <select
              className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-xs text-slate-300 outline-none focus:border-violet-400/50"
              onChange={(event) => setLocationFilter(event.target.value)}
              value={locationFilter}
            >
              <option>All locations</option>
              {locations.map((location) => (
                <option key={location} value={location}>
                  {location}
                </option>
              ))}
            </select>
          </label>
          <label className="min-w-0">
            <span className="mb-1.5 block text-[10px] text-slate-500">
              Experience keyword in description
            </span>
            <input
              className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-xs text-slate-300 outline-none placeholder:text-slate-600 focus:border-violet-400/50"
              onChange={(event) => setExperienceFilter(event.target.value)}
              placeholder="e.g. 3 years, senior"
              value={experienceFilter}
            />
          </label>
          <label className="min-w-0">
            <span className="mb-1.5 block text-[10px] text-slate-500">
              Application status
            </span>
            <select
              className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-xs text-slate-300 outline-none focus:border-violet-400/50"
              onChange={(event) => setStatusFilter(event.target.value)}
              value={statusFilter}
            >
              <option>All</option>
              {APPLICATION_STATUSES.map((status) => (
                <option key={status}>{status}</option>
              ))}
            </select>
          </label>
        </div>
        <p className="mt-3 text-[10px] leading-4 text-slate-600">
          Searches and filters use saved job data. The backend does not provide
          structured employment type, salary, experience level, or skills fields;
          description keyword search is used where applicable.
        </p>
      </section>

      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-slate-400" aria-live="polite">
          <span className="font-medium text-slate-200">
            {loading ? "Loading jobs…" : `${visibleJobs.length} saved jobs`}
          </span>
          {!loading && ` of ${jobs.length}`}
        </p>
        <button
          className="inline-flex min-h-9 items-center gap-2 rounded-lg border border-white/[0.08] px-3 text-[11px] text-slate-400 hover:bg-white/[0.04] hover:text-slate-200 disabled:opacity-50"
          disabled={loading}
          onClick={() => void refreshJobs()}
          type="button"
        >
          {loading ? (
            <LoaderCircle className="animate-spin" size={13} />
          ) : (
            <RefreshCw size={13} />
          )}
          Refresh
        </button>
        <button
          className="min-h-9 rounded-lg border border-white/[0.08] px-3 text-[11px] text-slate-400 hover:bg-white/[0.04]"
          onClick={() => setShowArchived((current) => !current)}
          type="button"
        >
          {showArchived ? "Show active jobs" : "Show archived jobs"}
        </button>
      </div>

      {listError && (
        <div
          className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-400/15 bg-rose-400/[0.05] p-4"
          role="alert"
        >
          <p className="flex items-start gap-2 text-xs text-rose-200">
            <AlertCircle className="mt-0.5 shrink-0" size={15} />
            {listError}
          </p>
          <button
            className="min-h-9 rounded-lg border border-rose-300/20 px-3 text-xs text-rose-100 hover:bg-rose-300/10"
            onClick={() => void refreshJobs()}
            type="button"
          >
            Retry
          </button>
        </div>
      )}

      {actionError && (
        <p className="mb-3 rounded-lg border border-rose-400/15 bg-rose-400/[0.05] p-3 text-xs text-rose-200" role="alert">
          {actionError}
        </p>
      )}

      {loading && !jobs.length ? (
        <div className="space-y-3" aria-label="Loading jobs" role="status">
          {[0, 1, 2].map((item) => (
            <div
              className="h-36 animate-pulse rounded-2xl border border-white/[0.06] bg-[#11111a]"
              key={item}
            />
          ))}
        </div>
      ) : !listError && visibleJobs.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-white/[0.1] bg-[#11111a] px-5 py-12 text-center">
          <BriefcaseBusiness className="mx-auto text-slate-600" size={25} />
          <h2 className="mt-3 text-sm font-medium text-slate-200">
            {jobs.length ? "No jobs match these filters" : "No saved jobs yet"}
          </h2>
          <p className="mx-auto mt-2 max-w-md text-xs leading-5 text-slate-500">
            {jobs.length
              ? "Try changing the search terms or filters."
              : "Save a job description to keep it here and create a matching application tracker entry."}
          </p>
          {!jobs.length && (
            <button
              className="mt-4 inline-flex min-h-10 items-center gap-2 rounded-lg bg-violet-500 px-3.5 text-xs font-semibold text-white hover:bg-violet-400"
              onClick={() => setShowForm(true)}
              type="button"
            >
              <Plus size={14} />
              Save a job
            </button>
          )}
        </div>
      ) : (
        <section aria-label="Saved jobs" className="space-y-3">
          {visibleJobs.map((job) => (
            <article
              className="min-w-0 rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 transition hover:border-violet-400/20 sm:p-5"
              key={job.id}
            >
              <div className="flex min-w-0 items-start gap-3">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-violet-400/10 text-violet-300">
                  <BriefcaseBusiness size={17} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex min-w-0 flex-col justify-between gap-3 md:flex-row md:items-start">
                    <div className="min-w-0">
                      <h2 className="break-words text-sm font-semibold text-slate-100">
                        {job.title}
                      </h2>
                      <p className="mt-1 break-words text-xs text-slate-400">
                        {job.company}
                      </p>
                    </div>
                    <StatusSelect
                      disabled={statusUpdatingId === job.id}
                      id={`job-status-${job.id}`}
                      onChange={(event) =>
                        void handleStatusChange(job, event.target.value)
                      }
                      value={job.application_status}
                    />
                  </div>

                  <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-[10px] text-slate-500">
                    {job.location && (
                      <span className="inline-flex min-w-0 items-center gap-1.5 break-words">
                        <MapPin className="shrink-0" size={12} />
                        {job.location}
                      </span>
                    )}
                    <span>Saved {formatDate(job.created_at)}</span>
                  </div>

                  <p className="mt-3 line-clamp-3 break-words text-xs leading-5 text-slate-400">
                    {job.description}
                  </p>

                  <div className="mt-4 flex flex-wrap items-center gap-2">
                    <button
                      aria-expanded={selectedJobId === job.id}
                      className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-violet-500 px-3 text-[11px] font-semibold text-white hover:bg-violet-400"
                      onClick={() => void handleOpenDetails(job.id)}
                      type="button"
                    >
                      <FileText size={13} />
                      {selectedJobId === job.id ? "Hide details" : "View details"}
                    </button>
                    {job.job_url && (
                      <a
                        className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-white/[0.08] px-3 text-[11px] text-slate-300 hover:bg-white/[0.04]"
                        href={job.job_url}
                        rel="noreferrer"
                        target="_blank"
                      >
                        <ExternalLink size={13} />
                        Original listing
                      </a>
                    )}
                    <button
                      aria-label={`Delete ${job.title} at ${job.company}`}
                      className="ml-auto inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-white/[0.08] px-3 text-[11px] text-slate-500 hover:border-rose-400/20 hover:text-rose-300 disabled:opacity-50"
                      disabled={deletingId === job.id}
                      onClick={() => void handleDelete(job)}
                      type="button"
                    >
                      {deletingId === job.id ? (
                        <LoaderCircle className="animate-spin" size={13} />
                      ) : (
                        <Trash2 size={13} />
                      )}
                      Delete
                    </button>
                  </div>

                  {selectedJobId === job.id && (
                    <div className="mt-4 border-t border-white/[0.06] pt-4">
                      {detailsLoading ? (
                        <p className="flex items-center gap-2 text-xs text-slate-500" role="status">
                          <LoaderCircle className="animate-spin" size={14} />
                          Loading job details…
                        </p>
                      ) : detailError ? (
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <p className="text-xs text-rose-300" role="alert">{detailError}</p>
                          <button
                            className="text-xs text-violet-300 hover:text-violet-200"
                            onClick={() => void loadJobDetails(job.id)}
                            type="button"
                          >
                            Retry
                          </button>
                        </div>
                      ) : jobDetails ? (
                        <>
                          <div className="flex flex-wrap items-start justify-between gap-3">
                            <div>
                              <h3 className="text-xs font-semibold text-slate-200">
                                {jobDetails.title} · {jobDetails.company}
                              </h3>
                              <p className="mt-1 text-[10px] text-slate-500">
                                {jobDetails.location || "Location not provided"} ·{" "}
                                {jobDetails.application_status}
                              </p>
                            </div>
                            {jobDetails.job_url && (
                              <a
                                aria-label="Open original job listing"
                                className="inline-flex items-center gap-1 text-[10px] text-violet-300 hover:text-violet-200"
                                href={jobDetails.job_url}
                                rel="noreferrer"
                                target="_blank"
                              >
                                Original listing <ArrowUpRight size={12} />
                              </a>
                            )}
                          </div>
                          <h4 className="mt-4 text-[11px] font-medium text-slate-300">
                            Job description
                          </h4>
                          <p className="mt-2 whitespace-pre-wrap break-words text-xs leading-5 text-slate-400">
                            {jobDetails.description ||
                              "Description not provided by the source."}
                          </p>

                          <section
                            aria-label="Personal job tracking details"
                            className="mt-4 rounded-xl border border-white/[0.06] bg-white/[0.02] p-3.5"
                          >
                            <h4 className="text-[11px] font-medium text-slate-300">
                              Personal notes and deadline
                            </h4>
                            <label className="mt-3 block">
                              <span className="mb-1.5 block text-[10px] text-slate-500">
                                Notes
                              </span>
                              <textarea
                                className="min-h-20 w-full resize-y rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 py-2 text-xs text-slate-200"
                                maxLength={5000}
                                onChange={(event) =>
                                  setNotesDraft(event.target.value)
                                }
                                value={notesDraft}
                              />
                            </label>
                            <label className="mt-3 block max-w-xs">
                              <span className="mb-1.5 block text-[10px] text-slate-500">
                                Application deadline
                              </span>
                              <input
                                className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 text-xs text-slate-200"
                                onChange={(event) =>
                                  setDeadlineDraft(event.target.value)
                                }
                                type="date"
                                value={deadlineDraft}
                              />
                            </label>
                            <div className="mt-3 flex flex-wrap gap-2">
                              <button
                                className="min-h-9 rounded-lg bg-violet-500 px-3 text-[10px] font-semibold text-white disabled:opacity-50"
                                disabled={metadataSaving}
                                onClick={() =>
                                  void handleSaveJobMetadata({
                                    notes: notesDraft,
                                    application_deadline: deadlineDraft
                                      ? new Date(
                                          `${deadlineDraft}T00:00:00.000Z`,
                                        ).toISOString()
                                      : null,
                                  })
                                }
                                type="button"
                              >
                                {metadataSaving ? "Saving…" : "Save details"}
                              </button>
                              <button
                                className="min-h-9 rounded-lg border border-white/[0.08] px-3 text-[10px] text-slate-300 disabled:opacity-50"
                                disabled={metadataSaving}
                                onClick={() =>
                                  void handleSaveJobMetadata({
                                    is_archived: !jobDetails.is_archived,
                                  })
                                }
                                type="button"
                              >
                                {jobDetails.is_archived ? "Restore job" : "Archive job"}
                              </button>
                            </div>
                            <p className="mt-2 text-[10px] text-slate-600">
                              Deadlines are stored as reminders in your tracker; no notification is sent.
                            </p>
                          </section>

                          <div className="mt-5 rounded-xl border border-white/[0.06] bg-white/[0.02] p-3.5">
                            <div className="flex items-start gap-2">
                              <Sparkles className="mt-0.5 shrink-0 text-violet-300" size={14} />
                              <div>
                                <h4 className="text-xs font-semibold text-slate-200">
                                  Match a resume
                                </h4>
                                <p className="mt-1 text-[10px] leading-4 text-slate-500">
                                  Matching runs only after you select a resume and click Match Resume.
                                </p>
                              </div>
                            </div>
                            <div className="mt-3 flex flex-col gap-2 sm:flex-row">
                              <label className="min-w-0 flex-1">
                                <span className="sr-only">Select resume to match</span>
                                <select
                                  className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-xs text-slate-300 outline-none focus:border-violet-400/50"
                                  disabled={resumesLoading || matching}
                                  onChange={(event) => {
                                    setSelectedResumeId(event.target.value);
                                    setMatchResult(null);
                                    setMatchError("");
                                  }}
                                  onFocus={() => void handleLoadResumes()}
                                  value={selectedResumeId}
                                >
                                  <option value="">
                                    {resumesLoading
                                      ? "Loading resumes…"
                                      : "Select your resume"}
                                  </option>
                                  {resumes.map((resume) => (
                                    <option key={resume.id} value={resume.id}>
                                      {resume.file_name}
                                    </option>
                                  ))}
                                </select>
                              </label>
                              <button
                                className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-violet-500 px-3.5 text-xs font-semibold text-white hover:bg-violet-400 disabled:cursor-not-allowed disabled:opacity-45"
                                disabled={!selectedResumeId || matching || resumesLoading}
                                onClick={() => void handleMatch()}
                                type="button"
                              >
                                {matching ? (
                                  <LoaderCircle className="animate-spin" size={14} />
                                ) : (
                                  <Sparkles size={14} />
                                )}
                                {matching ? "Matching…" : "Match Resume"}
                              </button>
                            </div>
                            {resumeError && (
                              <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-rose-300" role="alert">
                                {resumeError}
                                <button
                                  className="underline"
                                  onClick={() => {
                                    setResumes([]);
                                    void handleLoadResumes();
                                  }}
                                  type="button"
                                >
                                  Retry
                                </button>
                              </div>
                            )}
                            {resumesLoaded &&
                              !resumesLoading &&
                              !resumeError &&
                              resumes.length === 0 && (
                              <p className="mt-2 text-[11px] text-slate-500">
                                No resumes are available. Upload a PDF in Resume Analyzer first.
                              </p>
                            )}
                            {matchError && (
                              <p className="mt-3 text-xs text-rose-300" role="alert">
                                {matchError}
                              </p>
                            )}
                            <MatchResults result={matchResult} />
                          </div>
                        </>
                      ) : null}
                    </div>
                  )}
                </div>
              </div>
            </article>
          ))}
        </section>
      )}
      </div>
      )}
    </>
  );
}
