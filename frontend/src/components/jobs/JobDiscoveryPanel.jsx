import {
  AlertCircle,
  ArrowUpRight,
  Bookmark,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  LoaderCircle,
  RefreshCw,
  Search,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  getResumeAnalyses,
  getResumes,
} from "../../services/resumeService.js";
import {
  getJobDiscoveryProviders,
  saveDiscoveredJob,
  searchDiscoveredJobs,
} from "../../services/jobDiscoveryService.js";

const SOURCES = [
  "himalayas",
  "jobicy",
  "remotive",
  "arbeitnow",
  "greenhouse",
  "lever",
  "ashby",
  "linkedin",
  "indeed",
  "naukri",
  "wellfound",
  "internshala",
  "foundit",
];
const EMPLOYMENT_TYPES = [
  ["full_time", "Full-time"],
  ["part_time", "Part-time"],
  ["internship", "Internship"],
  ["contract", "Contract"],
  ["temporary", "Temporary"],
];
const WORK_MODES = [
  ["remote", "Remote"],
  ["hybrid", "Hybrid"],
  ["onsite", "On-site"],
];
const EXPERIENCE_LEVELS = [
  ["fresher", "Fresher"],
  ["entry-level", "Entry-level"],
  ["internship", "Internship"],
  ["experienced", "Experienced"],
];

function messageFor(error, action) {
  const status = error?.response?.status;
  if (status === 401) return "Your session expired. Sign in again to continue.";
  if (status === 429) return "Search is temporarily rate-limited. Please wait and retry.";
  if (status >= 500) return "The server could not complete this request.";
  if (error?.response) return `Could not ${action}. Check the search fields and try again.`;
  return `Could not ${action}. Check your connection and retry.`;
}

function sourceLabel(provider) {
  return provider?.display_name || provider?.provider || "Public job board";
}

function safeExternalUrl(value) {
  try {
    const url = new URL(value);
    const allowed = new Set([
      "linkedin.com",
      "www.linkedin.com",
      "indeed.com",
      "www.indeed.com",
      "naukri.com",
      "www.naukri.com",
      "wellfound.com",
      "www.wellfound.com",
      "internshala.com",
      "www.internshala.com",
      "foundit.in",
      "www.foundit.in",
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
    ]);
    return url.protocol === "https:" && allowed.has(url.hostname)
      ? url.toString()
      : null;
  } catch {
    return null;
  }
}

function FilterCheckboxes({ label, options, selected, onChange }) {
  return (
    <fieldset className="min-w-0">
      <legend className="mb-1.5 text-[10px] font-medium text-slate-400">
        {label}
      </legend>
      <div className="flex flex-wrap gap-2">
        {options.map(([value, name]) => (
          <label
            className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-white/[0.07] px-2 text-[10px] text-slate-300"
            key={value}
          >
            <input
              checked={selected.includes(value)}
              className="accent-violet-400"
              onChange={() => onChange(value)}
              type="checkbox"
            />
            {name}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function ProviderBadges({ providers }) {
  return (
    <div className="flex flex-wrap gap-1.5" aria-label="Provider status">
      {providers.map((provider) => (
        <span
          className={`rounded-full border px-2 py-1 text-[9px] ${
            provider.status === "active"
              ? "border-emerald-400/15 bg-emerald-400/[0.05] text-emerald-200"
              : provider.status === "error"
                ? "border-rose-400/15 bg-rose-400/[0.05] text-rose-200"
                : "border-white/[0.07] bg-white/[0.02] text-slate-500"
          }`}
          key={provider.provider}
          title={provider.message || provider.status}
        >
          {sourceLabel(provider)} ·{" "}
          {provider.integration_type === "external_search"
            ? "external search"
            : provider.status}
        </span>
      ))}
    </div>
  );
}

export default function JobDiscoveryPanel({
  activeTab,
  onTabChange,
  onJobSaved,
}) {
  const navigate = useNavigate();
  const [providers, setProviders] = useState([]);
  const [resumes, setResumes] = useState([]);
  const [selectedResumeId, setSelectedResumeId] = useState("");
  const [resumeAnalysis, setResumeAnalysis] = useState(null);
  const [resumeAnalysisLoading, setResumeAnalysisLoading] = useState(false);
  const [resumeAnalysisError, setResumeAnalysisError] = useState("");
  const [keywords, setKeywords] = useState("");
  const [company, setCompany] = useState("");
  const [location, setLocation] = useState("");
  const [skills, setSkills] = useState("");
  const [selectedSources, setSelectedSources] = useState(SOURCES);
  const [employmentTypes, setEmploymentTypes] = useState([]);
  const [experienceLevels, setExperienceLevels] = useState([]);
  const [workModes, setWorkModes] = useState([]);
  const [postedWithinDays, setPostedWithinDays] = useState("");
  const [salaryMin, setSalaryMin] = useState("");
  const [salaryMax, setSalaryMax] = useState("");
  const [salaryCurrency, setSalaryCurrency] = useState("");
  const [salaryPeriod, setSalaryPeriod] = useState("");
  const [sort, setSort] = useState("relevant");
  const [page, setPage] = useState(1);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [providersLoading, setProvidersLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [savingId, setSavingId] = useState("");
  const selectedResume =
    resumes.find((resume) => String(resume.id) === selectedResumeId) ||
    resumes.find((resume) => resume.is_primary) ||
    resumes[0] ||
    null;

  useEffect(() => {
    const controller = new AbortController();
    getJobDiscoveryProviders({ signal: controller.signal })
      .then((response) => setProviders(response.providers))
      .catch((loadError) => {
        if (loadError?.code !== "ERR_CANCELED") {
          setError(messageFor(loadError, "load provider status"));
        }
      })
      .finally(() => setProvidersLoading(false));
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!selectedResume) {
      setResumeAnalysis(null);
      setResumeAnalysisError("");
      return undefined;
    }

    const controller = new AbortController();
    setResumeAnalysis(null);
    setResumeAnalysisError("");
    setResumeAnalysisLoading(true);
    getResumeAnalyses(selectedResume.id, { signal: controller.signal })
      .then((analyses) => {
        const selectedAnalysis = analyses.find(
          (record) => record.resume_id === selectedResume.id,
        );
        setResumeAnalysis(selectedAnalysis?.analysis || null);
      })
      .catch((loadError) => {
        if (loadError?.code !== "ERR_CANCELED") {
          setResumeAnalysisError(messageFor(loadError, "load resume analysis"));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setResumeAnalysisLoading(false);
      });
    return () => controller.abort();
  }, [selectedResume?.id]);

  useEffect(() => {
    const controller = new AbortController();
    getResumes({ signal: controller.signal })
      .then(setResumes)
      .catch((loadError) => {
        if (loadError?.code !== "ERR_CANCELED") {
          setError(messageFor(loadError, "load resumes"));
        }
      });
    return () => controller.abort();
  }, []);

  function toggleValue(setter, current, value) {
    setter(
      current.includes(value)
        ? current.filter((entry) => entry !== value)
        : [...current, value],
    );
  }

  async function runSearch(nextPage = 1, refresh = false) {
    const suggestedRole = resumeAnalysis?.suggested_job_roles?.[0] || "";
    const parsedSkills = skills
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean)
      .slice(0, 20);
    if (
      !keywords.trim() &&
      !company.trim() &&
      !location.trim() &&
      parsedSkills.length === 0 &&
      !suggestedRole
    ) {
      setError("Enter a role, company, location, or skill to search.");
      return;
    }
    if (
      (salaryMin && Number(salaryMin) < 0) ||
      (salaryMax && Number(salaryMax) < 0) ||
      (salaryMin && salaryMax && Number(salaryMin) > Number(salaryMax))
    ) {
      setError("Enter a valid salary range.");
      return;
    }
    if ((salaryMin || salaryMax) && (!salaryCurrency || !salaryPeriod)) {
      setError("Choose a salary currency and period to compare reported ranges.");
      return;
    }
    setPage(nextPage);
    setLoading(true);
    setError("");
    setNotice("");
    try {
      const response = await searchDiscoveredJobs({
        keywords: keywords.trim() || suggestedRole || null,
        company: company.trim() || null,
        location: location.trim() || null,
        skills: parsedSkills,
        sources: selectedSources,
        employment_types: employmentTypes,
        experience_levels: experienceLevels,
        work_modes: workModes,
        posted_within_days: postedWithinDays
          ? Number(postedWithinDays)
          : null,
        salary_min: salaryMin ? Number(salaryMin) : null,
        salary_max: salaryMax ? Number(salaryMax) : null,
        salary_currency: salaryCurrency || null,
        salary_period: salaryPeriod || null,
        page: nextPage,
        page_size: 20,
        resume_id: selectedResume?.id ?? null,
        sort,
        refresh,
      });
      setResult(response);
      setProviders(response.providers);
    } catch (searchError) {
      setError(messageFor(searchError, "search jobs"));
    } finally {
      setLoading(false);
    }
  }

  async function saveJob(job) {
    if (savingId) return;
    setSavingId(job.id);
    setError("");
    setNotice("");
    try {
      const saved = await saveDiscoveredJob({
        provider: job.provider,
        external_job_id: job.external_job_id,
        title: job.title,
        company: job.company,
        location: job.location,
        description: job.description,
        job_url: job.job_url,
        apply_url: job.apply_url,
        employment_type: job.employment_type,
        experience_level: job.experience_level,
        work_mode: job.work_mode,
        department: job.department,
        team: job.team,
        skills: job.skills,
        salary_min: job.salary_min,
        salary_max: job.salary_max,
        salary_currency: job.salary_currency,
        salary_period: job.salary_period,
        posted_at: job.posted_at,
        application_deadline: job.application_deadline,
        sources: job.sources,
        fetched_at: job.fetched_at,
      });
      setNotice(`${saved.title} at ${saved.company} is in your saved jobs.`);
      await onJobSaved?.();
    } catch (saveError) {
      setError(messageFor(saveError, "save this job"));
    } finally {
      setSavingId("");
    }
  }

  const pageCount = result
    ? Math.max(1, Math.ceil(result.total / result.page_size))
    : 1;

  return (
    <section
      aria-label="Job discovery"
      className="mb-6 rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 sm:p-5"
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">
            Multi-source job discovery
          </h2>
          <p className="mt-1 text-[11px] text-slate-500">
            Public board API listings are separate from external platform search links.
          </p>
        </div>
        <nav aria-label="Job search sections" className="flex flex-wrap gap-2">
          <button
            className="min-h-9 rounded-lg border border-violet-400/25 bg-violet-400/[0.08] px-3 text-[11px] font-medium text-violet-200 hover:bg-violet-400/[0.15]"
            onClick={() => navigate("/job-recommendations")}
            type="button"
          >
            Jobs Matched to My Resume
          </button>
          <button
            aria-current={activeTab === "discover" ? "page" : undefined}
            className={`min-h-9 rounded-lg px-3 text-[11px] ${
              activeTab === "discover"
                ? "bg-violet-500 text-white"
                : "border border-white/[0.08] text-slate-400"
            }`}
            onClick={() => onTabChange("discover")}
            type="button"
          >
            Search All Jobs
          </button>
          <button
            aria-current={activeTab === "saved" ? "page" : undefined}
            className={`min-h-9 rounded-lg px-3 text-[11px] ${
              activeTab === "saved"
                ? "bg-violet-500 text-white"
                : "border border-white/[0.08] text-slate-400"
            }`}
            onClick={() => onTabChange("saved")}
            type="button"
          >
            Saved Jobs
          </button>
          <button
            className="min-h-9 rounded-lg border border-white/[0.08] px-3 text-[11px] text-slate-400"
            onClick={() => navigate("/applications")}
            type="button"
          >
            Applications
          </button>
        </nav>
      </div>

      {activeTab === "discover" && (
        <>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              void runSearch();
            }}
          >
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <label className="min-w-0">
                <span className="mb-1.5 block text-[10px] text-slate-400">
                  Job title or keywords
                </span>
                <input
                  className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 text-xs text-slate-200 outline-none focus:border-violet-400/50"
                  maxLength={200}
                  onChange={(event) => setKeywords(event.target.value)}
                  placeholder="Python Developer"
                  value={keywords}
                />
              </label>
              <label className="min-w-0">
                <span className="mb-1.5 block text-[10px] text-slate-400">Company</span>
                <input
                  className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 text-xs text-slate-200 outline-none focus:border-violet-400/50"
                  maxLength={200}
                  onChange={(event) => setCompany(event.target.value)}
                  value={company}
                />
              </label>
              <label className="min-w-0">
                <span className="mb-1.5 block text-[10px] text-slate-400">Location</span>
                <input
                  className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 text-xs text-slate-200 outline-none focus:border-violet-400/50"
                  maxLength={200}
                  onChange={(event) => setLocation(event.target.value)}
                  placeholder="Hyderabad"
                  value={location}
                />
              </label>
              <label className="min-w-0">
                <span className="mb-1.5 block text-[10px] text-slate-400">
                  Additional skills (comma-separated)
                </span>
                <input
                  className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 text-xs text-slate-200 outline-none focus:border-violet-400/50"
                  onChange={(event) => setSkills(event.target.value)}
                  placeholder="Python, FastAPI"
                  value={skills}
                />
              </label>
              <label className="min-w-0">
                <span className="mb-1.5 block text-[10px] text-slate-400">
                  Compare against resume
                </span>
                <select
                  className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-xs text-slate-200"
                  onChange={(event) => setSelectedResumeId(event.target.value)}
                  value={selectedResumeId}
                >
                  <option value="">Primary resume (default)</option>
                  {resumes.map((resume) => (
                    <option key={resume.id} value={resume.id}>
                      {resume.file_name}
                      {resume.is_primary ? " · Primary" : ""}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {selectedResume && (
              <div className="rounded-lg border border-white/[0.06] bg-white/[0.02] p-3">
                <p className="text-[10px] font-medium text-slate-300">
                  Resume-based search and matching
                </p>
                {resumeAnalysisLoading ? (
                  <p className="mt-1 text-[10px] text-slate-500">
                    Loading the selected resume profile…
                  </p>
                ) : resumeAnalysisError ? (
                  <p className="mt-1 text-[10px] text-rose-200" role="alert">
                    {resumeAnalysisError}
                  </p>
                ) : resumeAnalysis ? (
                  <>
                    <p className="mt-1 text-[10px] text-slate-500">
                      {resumeAnalysis.technical_skills?.length
                        ? `Match scores use ${resumeAnalysis.technical_skills.join(", ")} from ${selectedResume.file_name}.`
                        : "No technical skills were extracted. Review the resume analysis to improve matching."}
                    </p>
                    {resumeAnalysis.suggested_job_roles?.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        <span className="self-center text-[9px] text-slate-600">
                          Suggested roles:
                        </span>
                        {resumeAnalysis.suggested_job_roles.slice(0, 5).map((role) => (
                          <button
                            className="rounded-full border border-violet-300/10 px-2 py-1 text-[9px] text-violet-200 hover:bg-violet-300/[0.06]"
                            key={role}
                            onClick={() => setKeywords(role)}
                            type="button"
                          >
                            {role}
                          </button>
                        ))}
                      </div>
                    )}
                  </>
                ) : (
                  <p className="mt-1 text-[10px] text-slate-500">
                    Analyze this resume first to use extracted skills and suggested roles.
                  </p>
                )}
              </div>
            )}

            <div className="grid gap-4 lg:grid-cols-2">
              <fieldset>
                <legend className="mb-1.5 text-[10px] font-medium text-slate-400">
                  Sources
                </legend>
                <div className="flex flex-wrap gap-2">
                  {providers.map((provider) => (
                    <label
                      className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-white/[0.07] px-2 text-[10px] text-slate-300"
                      key={provider.provider}
                    >
                      <input
                        checked={selectedSources.includes(provider.provider)}
                        className="accent-violet-400"
                        onChange={() =>
                          toggleValue(
                            setSelectedSources,
                            selectedSources,
                            provider.provider,
                          )
                        }
                        type="checkbox"
                      />
                      {sourceLabel(provider)}
                    </label>
                  ))}
                </div>
              </fieldset>
              <FilterCheckboxes
                label="Employment type"
                onChange={(value) =>
                  toggleValue(setEmploymentTypes, employmentTypes, value)
                }
                options={EMPLOYMENT_TYPES}
                selected={employmentTypes}
              />
              <FilterCheckboxes
                label="Experience"
                onChange={(value) =>
                  toggleValue(setExperienceLevels, experienceLevels, value)
                }
                options={EXPERIENCE_LEVELS}
                selected={experienceLevels}
              />
              <FilterCheckboxes
                label="Work mode"
                onChange={(value) => toggleValue(setWorkModes, workModes, value)}
                options={WORK_MODES}
                selected={workModes}
              />
            </div>

            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <label>
                <span className="mb-1.5 block text-[10px] text-slate-400">
                  Posted within
                </span>
                <select
                  className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-xs text-slate-200"
                  onChange={(event) => setPostedWithinDays(event.target.value)}
                  value={postedWithinDays}
                >
                  <option value="">Any date</option>
                  <option value="1">24 hours</option>
                  <option value="3">3 days</option>
                  <option value="7">7 days</option>
                  <option value="30">30 days</option>
                </select>
              </label>
              <label>
                <span className="mb-1.5 block text-[10px] text-slate-400">
                  Minimum salary (as reported)
                </span>
                <input
                  className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 text-xs text-slate-200"
                  min="0"
                  onChange={(event) => setSalaryMin(event.target.value)}
                  type="number"
                  value={salaryMin}
                />
              </label>
              <label>
                <span className="mb-1.5 block text-[10px] text-slate-400">
                  Salary currency
                </span>
                <input
                  className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 text-xs uppercase text-slate-200"
                  maxLength={3}
                  onChange={(event) =>
                    setSalaryCurrency(event.target.value.toUpperCase())
                  }
                  placeholder="USD"
                  value={salaryCurrency}
                />
              </label>
              <label>
                <span className="mb-1.5 block text-[10px] text-slate-400">
                  Salary period
                </span>
                <select
                  className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-xs text-slate-200"
                  onChange={(event) => setSalaryPeriod(event.target.value)}
                  value={salaryPeriod}
                >
                  <option value="">Not filtering by salary</option>
                  <option value="hour">Hourly</option>
                  <option value="month">Monthly</option>
                  <option value="year">Yearly</option>
                </select>
              </label>
              <label>
                <span className="mb-1.5 block text-[10px] text-slate-400">
                  Maximum salary (as reported)
                </span>
                <input
                  className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 text-xs text-slate-200"
                  min="0"
                  onChange={(event) => setSalaryMax(event.target.value)}
                  type="number"
                  value={salaryMax}
                />
              </label>
              <label>
                <span className="mb-1.5 block text-[10px] text-slate-400">Sort</span>
                <select
                  className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0b0b12] px-2.5 text-xs text-slate-200"
                  onChange={(event) => setSort(event.target.value)}
                  value={sort}
                >
                  <option value="relevant">Most relevant</option>
                  <option value="newest">Newest</option>
                  <option value="match_score">Resume match</option>
                  <option value="company">Company name</option>
                </select>
              </label>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2">
              <button
                className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-white/[0.08] px-3 text-xs text-slate-300 disabled:opacity-50"
                disabled={loading || !result}
                onClick={() => void runSearch(1, true)}
                type="button"
              >
                <RefreshCw size={13} />
                Refresh
              </button>
              <button
                className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-violet-500 px-4 text-xs font-semibold text-white hover:bg-violet-400 disabled:opacity-50"
                disabled={loading || selectedSources.length === 0}
                type="submit"
              >
                {loading ? (
                  <LoaderCircle className="animate-spin" size={14} />
                ) : (
                  <Search size={14} />
                )}
                {loading ? "Searching…" : "Search jobs"}
              </button>
            </div>
          </form>

          {error && (
            <div
              className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-400/15 bg-rose-400/[0.05] p-3 text-xs text-rose-200"
              role="alert"
            >
              <span className="flex items-start gap-2">
                <AlertCircle className="mt-0.5 shrink-0" size={14} />
                {error}
              </span>
              {result && (
                <button
                  className="underline"
                  onClick={() => void runSearch(page)}
                  type="button"
                >
                  Retry
                </button>
              )}
            </div>
          )}
          {notice && (
            <p
              className="mt-3 flex items-center gap-2 text-xs text-emerald-200"
              role="status"
            >
              <CheckCircle2 size={14} />
              {notice}
            </p>
          )}

          {!providersLoading && <ProviderBadges providers={providers} />}

          {result && (
            <>
              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.06] pt-4">
                <p className="text-[11px] text-slate-400" aria-live="polite">
                  {result.total.toLocaleString()} public API listing
                  {result.total === 1 ? "" : "s"} · fetched{" "}
                  {new Date(result.fetched_at).toLocaleString()}
                </p>
                <p className="text-[10px] text-slate-500">
                  Experience matches are unknown unless the provider supplies usable data.
                </p>
              </div>

              {result.external_searches.length > 0 && (
                <div className="mt-3 rounded-xl border border-sky-400/15 bg-sky-400/[0.04] p-3">
                  <p className="mb-2 text-[10px] font-semibold text-sky-200">
                    External Search — opens platform results, not retrieved listings
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {result.external_searches.map((item) => {
                      const href = safeExternalUrl(item.search_url);
                      return href ? (
                        <a
                          className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-sky-300/15 px-2.5 text-[10px] text-sky-100 hover:bg-sky-300/[0.06]"
                          href={href}
                          key={item.provider}
                          rel="noopener noreferrer"
                          target="_blank"
                        >
                          {item.display_name}
                          <ArrowUpRight aria-hidden="true" size={12} />
                        </a>
                      ) : null;
                    })}
                  </div>
                </div>
              )}

              {loading ? (
                <div className="mt-4 flex items-center justify-center gap-2 py-8 text-xs text-slate-400">
                  <LoaderCircle className="animate-spin" size={15} />
                  Updating listings…
                </div>
              ) : result.jobs.length ? (
                <div className="mt-4 space-y-3">
                  {result.jobs.map((job) => {
                    const href = safeExternalUrl(job.job_url);
                    return (
                      <article
                        className="min-w-0 rounded-xl border border-white/[0.07] bg-[#0d0d15] p-4"
                        key={job.id}
                      >
                        <div className="flex min-w-0 flex-col justify-between gap-3 sm:flex-row">
                          <div className="min-w-0">
                            <h3 className="break-words text-sm font-semibold text-slate-100">
                              {job.title}
                            </h3>
                            <p className="mt-1 break-words text-xs text-slate-300">
                              {job.company}
                            </p>
                            <p className="mt-1 break-words text-[10px] text-slate-500">
                              {job.location || "Location not provided"}
                              {job.work_mode ? ` · ${job.work_mode}` : ""}
                              {job.department ? ` · ${job.department}` : ""}
                              {job.employment_type
                                ? ` · ${job.employment_type.replace("_", " ")}`
                                : ""}
                            </p>
                          </div>
                          <div className="flex shrink-0 flex-wrap items-start gap-2">
                            <span className="rounded-full bg-violet-400/10 px-2.5 py-1 text-[10px] text-violet-200">
                              {job.match_score === null
                                ? "Match unavailable"
                                : `${job.match_score}% skill match`}
                            </span>
                            <span className="rounded-full border border-white/[0.07] px-2.5 py-1 text-[9px] text-slate-400">
                              {job.provider}
                            </span>
                          </div>
                        </div>
                        <p className="mt-3 line-clamp-4 break-words text-xs leading-5 text-slate-400">
                          {job.description || "Description not provided by the source."}
                        </p>
                        {job.skills.length > 0 && (
                          <p className="mt-2 break-words text-[10px] text-slate-500">
                            Provider-listed skills: {job.skills.join(", ")}
                          </p>
                        )}
                        {job.matching_skills?.length > 0 && (
                          <p className="mt-1 break-words text-[10px] text-emerald-300/80">
                            Matched skills: {job.matching_skills.join(", ")}
                          </p>
                        )}
                        {job.missing_skills?.length > 0 && (
                          <p className="mt-1 break-words text-[10px] text-amber-200/80">
                            Missing skills: {job.missing_skills.join(", ")}
                          </p>
                        )}
                        {job.team && (
                          <p className="mt-1 text-[10px] text-slate-500">
                            Team: {job.team}
                          </p>
                        )}
                        {job.match_explanation && (
                          <p className="mt-2 text-[10px] leading-4 text-slate-500">
                            {job.match_explanation}
                          </p>
                        )}
                        <div className="mt-3 flex flex-wrap items-center gap-2">
                          <button
                            className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-violet-500 px-3 text-[10px] font-semibold text-white hover:bg-violet-400 disabled:opacity-50"
                            disabled={savingId === job.id}
                            onClick={() => void saveJob(job)}
                            type="button"
                          >
                            {savingId === job.id ? (
                              <LoaderCircle className="animate-spin" size={12} />
                            ) : (
                              <Bookmark size={12} />
                            )}
                            Save job
                          </button>
                          {href && (
                            <a
                              className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-white/[0.08] px-3 text-[10px] text-slate-300 hover:bg-white/[0.04]"
                              href={href}
                              rel="noopener noreferrer"
                              target="_blank"
                            >
                              Original posting
                              <ArrowUpRight aria-hidden="true" size={12} />
                            </a>
                          )}
                          {job.posted_at && (
                            <time
                              className="ml-auto text-[10px] text-slate-600"
                              dateTime={job.posted_at}
                            >
                              Posted {new Date(job.posted_at).toLocaleDateString()}
                            </time>
                          )}
                        </div>
                      </article>
                    );
                  })}
                </div>
              ) : (
                <p className="mt-4 rounded-xl border border-dashed border-white/[0.1] px-4 py-8 text-center text-xs text-slate-500">
                  {result.providers?.some(
                    (provider) =>
                      provider.integration_type === "public_api" &&
                      provider.status === "error",
                  )
                    ? "One or more public job sources could not be reached right now, so results may be incomplete. Please retry shortly or use the external search links above."
                    : "No public API listings matched these filters. External search links above may show other platform results."}
                </p>
              )}

              <div className="mt-4 flex items-center justify-between gap-3">
                <button
                  className="inline-flex min-h-9 items-center gap-1 rounded-lg border border-white/[0.08] px-3 text-[10px] text-slate-300 disabled:opacity-40"
                  disabled={loading || page <= 1}
                  onClick={() => void runSearch(page - 1)}
                  type="button"
                >
                  <ChevronLeft size={13} />
                  Previous
                </button>
                <span className="text-[10px] text-slate-500">
                  Page {page} of {pageCount}
                </span>
                <button
                  className="inline-flex min-h-9 items-center gap-1 rounded-lg border border-white/[0.08] px-3 text-[10px] text-slate-300 disabled:opacity-40"
                  disabled={loading || page >= pageCount}
                  onClick={() => void runSearch(page + 1)}
                  type="button"
                >
                  Next
                  <ChevronRight size={13} />
                </button>
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
}
