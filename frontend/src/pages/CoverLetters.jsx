import {
  AlertCircle,
  Check,
  CheckCircle2,
  Clipboard,
  Download,
  ExternalLink,
  FileText,
  LoaderCircle,
  Mail,
  MapPin,
  RefreshCw,
  Send,
  Sparkles,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import PageHeader from "../components/PageHeader.jsx";
import api from "../lib/api.js";

function getErrorMessage(error, operation) {
  const status = error?.response?.status;
  if (operation === "generate") {
    const serverCode = error?.response?.data?.error?.code;
    const serverMessage = error?.response?.data?.error?.message;
    const safeServerMessage =
      typeof serverMessage === "string" && serverMessage.trim()
        ? serverMessage.trim()
        : "";
    if (status === 504) {
      return safeServerMessage || "Gemini took too long to respond. Please retry.";
    }
    if (status === 503) {
      return safeServerMessage || "Gemini is temporarily unavailable.";
    }
    if (status === 429) {
      return safeServerMessage || "Gemini request quota or rate limit reached.";
    }
    if (status === 502 && safeServerMessage) {
      return safeServerMessage;
    }
    if (status === 500 && safeServerMessage) {
      return safeServerMessage;
    }
    if (status === 404 && serverCode === "resume_file_unavailable") {
      return (
        safeServerMessage ||
        "The selected resume file is unavailable on the server. Re-upload the resume and try again."
      );
    }
    if (status === 422 && safeServerMessage) {
      return safeServerMessage;
    }
    if (!error?.response) {
      return "Check your backend connection.";
    }
  }
  if (status === 401) {
    return "Your session is missing or expired. Sign in again, then retry.";
  }
  if (status === 403) {
    return operation === "draft"
      ? "Gmail is not authorized for this action. Reconnect Gmail and try again."
      : "You do not have permission to use this item.";
  }
  if (status === 404) {
    return operation === "generate"
      ? "The selected resume or job could not be found. Refresh the page and select it again."
      : "A Gmail account is not connected yet. Connect Gmail to create a draft.";
  }
  if (status === 422) {
    return "Some information is missing or invalid. Review the fields and try again.";
  }
  if (status === 429) {
    return "This service is temporarily rate limited. Please wait a moment and try again.";
  }
  if (status >= 500) {
    return operation === "draft"
      ? "Gmail could not create the draft right now. Your email has not been sent."
      : "The AI service could not generate a cover letter right now. Please try again.";
  }
  return error?.response
    ? "The request could not be completed. Please review your selections and retry."
    : "Could not reach the server. Check your connection and try again.";
}

function getSubject(job) {
  if (!job) return "";
  return `Application for ${job.title} – ${job.company}`;
}

export default function CoverLettersPage() {
  const [resumes, setResumes] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [selectedResumeId, setSelectedResumeId] = useState("");
  const [selectedJobId, setSelectedJobId] = useState("");
  const [resumeLoading, setResumeLoading] = useState(true);
  const [jobsLoading, setJobsLoading] = useState(true);
  const [resumeError, setResumeError] = useState("");
  const [jobsError, setJobsError] = useState("");
  const [gmailStatus, setGmailStatus] = useState(null);
  const [gmailLoading, setGmailLoading] = useState(true);
  const [gmailError, setGmailError] = useState("");
  const [connectingGmail, setConnectingGmail] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [generated, setGenerated] = useState(null);
  const [coverLetter, setCoverLetter] = useState("");
  const [recipient, setRecipient] = useState("");
  const [recipientError, setRecipientError] = useState("");
  const [subject, setSubject] = useState("");
  const [creatingDraft, setCreatingDraft] = useState(false);
  const [draftResult, setDraftResult] = useState(null);
  const [notice, setNotice] = useState(null);

  const refreshGmailStatus = useCallback(async () => {
    setGmailLoading(true);
    setGmailError("");
    try {
      const { data } = await api.get("/gmail/status");
      setGmailStatus(data);
    } catch (error) {
      setGmailStatus(null);
      setGmailError(getErrorMessage(error, "status"));
    } finally {
      setGmailLoading(false);
    }
  }, []);

  const loadLists = useCallback(() => {
    let active = true;
    setResumeLoading(true);
    setResumeError("");
    setJobsLoading(true);
    setJobsError("");

    api
      .get("/resumes/")
      .then(({ data }) => {
        if (!active) return;
        if (!Array.isArray(data?.resumes)) {
          setResumes([]);
          setSelectedResumeId("");
          setResumeError(
            "Received an unexpected response while loading resumes. Please retry.",
          );
          return;
        }
        const resumeList = data.resumes;
        setResumes(resumeList);
        const primary = resumeList.find((resume) => resume?.is_primary);
        setSelectedResumeId(
          primary
            ? String(primary.id)
            : resumeList.length
              ? String(resumeList[0].id)
              : "",
        );
      })
      .catch((error) => {
        if (active) {
          setResumes([]);
          setResumeError(getErrorMessage(error, "list"));
        }
      })
      .finally(() => {
        if (active) setResumeLoading(false);
      });

    api
      .get("/jobs/")
      .then(({ data }) => {
        if (!active) return;
        if (!Array.isArray(data?.jobs)) {
          setJobs([]);
          setJobsError(
            "Received an unexpected response while loading saved jobs. Please retry.",
          );
          return;
        }
        setJobs(data.jobs);
      })
      .catch((error) => {
        if (active) {
          setJobs([]);
          setJobsError(getErrorMessage(error, "list"));
        }
      })
      .finally(() => {
        if (active) setJobsLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const cleanup = loadLists();
    void refreshGmailStatus();
    return cleanup;
  }, [loadLists, refreshGmailStatus]);

  const safeJobs = Array.isArray(jobs) ? jobs : [];
  const selectedJob = safeJobs.find(
    (job) => String(job?.id) === selectedJobId,
  );
  const canGenerate =
    Boolean(selectedResumeId && selectedJobId) &&
    !generating &&
    !resumeLoading &&
    !jobsLoading;
  const recipientIsValid =
    recipient.length <= 254 &&
    /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(recipient.trim());

  async function handleGenerate(event) {
    event?.preventDefault();
    if (!selectedResumeId || !selectedJobId || generating) return;

    setGenerating(true);
    setNotice(null);
    setDraftResult(null);
    try {
      const { data } = await api.post(
        "/cover-letters/generate",
        {
          resume_id: Number(selectedResumeId),
          job_id: Number(selectedJobId),
        },
        { timeout: 65_000 },
      );
      if (
        typeof data?.cover_letter !== "string" ||
        !data.cover_letter.trim()
      ) {
        setNotice({
          type: "error",
          message: "The AI provider returned an empty cover letter. Please retry.",
          retryable: true,
        });
        return;
      }
      setGenerated(data);
      setCoverLetter(data.cover_letter);
      setSubject(`Application for ${data.job_title} – ${data.company}`);
    } catch (error) {
      setNotice({
        type: "error",
        message: getErrorMessage(error, "generate"),
        retryable:
          [429, 500, 502, 503, 504].includes(error?.response?.status) ||
          !error?.response,
      });
    } finally {
      setGenerating(false);
    }
  }

  async function handleConnectGmail() {
    if (connectingGmail) return;
    setConnectingGmail(true);
    setGmailError("");
    try {
      const { data } = await api.get("/gmail/oauth/start");
      const authorizationUrl = new URL(data.authorization_url);
      if (
        authorizationUrl.protocol !== "https:" ||
        authorizationUrl.hostname !== "accounts.google.com"
      ) {
        throw new Error("Invalid authorization URL.");
      }
      window.location.assign(authorizationUrl.toString());
    } catch (error) {
      setGmailError(
        error?.response
          ? getErrorMessage(error, "connect")
          : "Gmail connection could not be started. Check the server configuration and try again.",
      );
      setConnectingGmail(false);
    }
  }

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(coverLetter);
      setNotice({ type: "success", message: "Cover letter copied to clipboard." });
    } catch {
      setNotice({
        type: "error",
        message: "Clipboard access is unavailable in this browser.",
      });
    }
  }

  function handleDownload() {
    if (!coverLetter) return;
    const blob = new Blob([coverLetter], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    const safeName = `${generated?.company || "cover-letter"}-${generated?.job_title || "role"}`
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "");
    anchor.href = url;
    anchor.download = `${safeName || "cover-letter"}.txt`;
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  }

  async function handleCreateDraft(event) {
    event.preventDefault();
    if (!gmailStatus?.connected || creatingDraft) return;

    if (!recipientIsValid) {
      setRecipientError("Enter a valid recipient email address.");
      return;
    }
    if (!subject.trim() || !coverLetter.trim()) {
      setNotice({
        type: "error",
        message: "Subject and cover-letter text are required to create a draft.",
      });
      return;
    }

    setRecipientError("");
    setNotice(null);
    setCreatingDraft(true);
    setDraftResult(null);
    try {
      const { data } = await api.post("/gmail/drafts", {
        recipient: recipient.trim(),
        subject: subject.trim(),
        body: coverLetter,
      });
      setDraftResult(data);
    } catch (error) {
      setNotice({
        type: "error",
        message: getErrorMessage(error, "draft"),
      });
    } finally {
      setCreatingDraft(false);
    }
  }

  function updateCoverLetter(value) {
    setCoverLetter(value);
    setDraftResult(null);
  }

  return (
    <>
      <PageHeader
        eyebrow="Personalized application writing"
        title="AI Cover Letter Generator"
        description="Generate personalized, job-specific cover letters using your resume and AI. Review and edit the letter before saving it as a Gmail draft."
      />

      {notice && (
        <div
          className={`mb-5 flex items-start gap-2 rounded-xl border px-4 py-3 text-sm ${
            notice.type === "success"
              ? "border-emerald-400/20 bg-emerald-400/[0.06] text-emerald-200"
              : "border-rose-400/20 bg-rose-400/[0.06] text-rose-200"
          }`}
          role={notice.type === "success" ? "status" : "alert"}
        >
          {notice.type === "success" ? (
            <CheckCircle2 aria-hidden="true" className="mt-0.5 shrink-0" size={16} />
          ) : (
            <AlertCircle aria-hidden="true" className="mt-0.5 shrink-0" size={16} />
          )}
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <p>{notice.message}</p>
            {notice.retryable && (
              <button
                className="inline-flex items-center gap-1 font-semibold underline underline-offset-2 disabled:opacity-50"
                disabled={generating}
                onClick={() => void handleGenerate()}
                type="button"
              >
                <RefreshCw aria-hidden="true" size={13} />
                Retry
              </button>
            )}
          </div>
        </div>
      )}

      <section
        aria-label="Select resume and job"
        className="grid gap-5 xl:grid-cols-2"
      >
        <article className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-5 sm:p-6">
          <div className="mb-5 flex items-center gap-3">
            <span className="flex size-10 items-center justify-center rounded-xl bg-violet-400/10 text-violet-300">
              <FileText aria-hidden="true" size={18} />
            </span>
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Choose a resume</h2>
              <p className="mt-1 text-[11px] text-slate-500">
                Select a resume to personalize your letter.
              </p>
            </div>
          </div>

          {resumeLoading ? (
            <div className="flex items-center gap-2 py-4 text-xs text-slate-400" role="status">
              <LoaderCircle aria-hidden="true" className="animate-spin" size={15} />
              Loading your resumes…
            </div>
          ) : resumeError ? (
            <div className="rounded-lg border border-rose-400/15 bg-rose-400/[0.04] px-3 py-2 text-xs text-rose-200" role="alert">
              <p>{resumeError}</p>
              <button
                className="mt-2 inline-flex items-center gap-1 font-semibold underline underline-offset-2"
                onClick={() => loadLists()}
                type="button"
              >
                <RefreshCw aria-hidden="true" size={12} />
                Retry loading resumes
              </button>
            </div>
          ) : resumes.length === 0 ? (
            <div className="rounded-xl border border-dashed border-white/10 px-4 py-5 text-center">
              <p className="text-xs text-slate-300">You haven’t uploaded a resume yet.</p>
              <Link
                className="mt-3 inline-flex text-xs font-medium text-violet-300 hover:text-violet-200"
                to="/resume-analyzer"
              >
                Go to Resume Analyzer
              </Link>
            </div>
          ) : (
            <label className="block">
              <span className="sr-only">Resume</span>
              <select
                className="min-h-12 w-full rounded-xl border border-white/[0.08] bg-[#0d0d15] px-3.5 text-sm text-slate-200 outline-none transition focus:border-violet-400/50 focus:ring-2 focus:ring-violet-400/10"
                onChange={(event) => {
                  if (
                    generated &&
                    coverLetter !== generated.cover_letter &&
                    !window.confirm(
                      "Changing resumes will discard your current edits. Continue?",
                    )
                  ) {
                    return;
                  }
                  setSelectedResumeId(event.target.value);
                  setGenerated(null);
                  setCoverLetter("");
                  setDraftResult(null);
                }}
                value={selectedResumeId}
              >
                <option value="">Select a resume</option>
                {resumes.map((resume) => (
                  <option key={resume.id} value={resume.id}>
                    {resume.file_name} · Uploaded{" "}
                    {new Date(resume.uploaded_at).toLocaleDateString()}
                  </option>
                ))}
              </select>
            </label>
          )}
        </article>

        <article className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-5 sm:p-6">
          <div className="mb-5 flex items-center gap-3">
            <span className="flex size-10 items-center justify-center rounded-xl bg-indigo-400/10 text-indigo-300">
              <Mail aria-hidden="true" size={18} />
            </span>
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Choose a saved job</h2>
              <p className="mt-1 text-[11px] text-slate-500">
                We’ll align your experience with this role.
              </p>
            </div>
          </div>

          {jobsLoading ? (
            <div className="flex items-center gap-2 py-4 text-xs text-slate-400" role="status">
              <LoaderCircle aria-hidden="true" className="animate-spin" size={15} />
              Loading your saved jobs…
            </div>
          ) : jobsError ? (
            <div className="rounded-lg border border-rose-400/15 bg-rose-400/[0.04] px-3 py-2 text-xs text-rose-200" role="alert">
              <p>{jobsError}</p>
              <button
                className="mt-2 inline-flex items-center gap-1 font-semibold underline underline-offset-2"
                onClick={() => loadLists()}
                type="button"
              >
                <RefreshCw aria-hidden="true" size={12} />
                Retry loading jobs
              </button>
            </div>
          ) : jobs.length === 0 ? (
            <div className="rounded-xl border border-dashed border-white/10 px-4 py-5 text-center">
              <p className="text-xs text-slate-300">You don’t have any saved jobs yet.</p>
              <Link
                className="mt-3 inline-flex text-xs font-medium text-violet-300 hover:text-violet-200"
                to="/job-search"
              >
                Go to Job Search
              </Link>
            </div>
          ) : (
            <label className="block">
              <span className="sr-only">Saved job</span>
              <select
                className="min-h-12 w-full rounded-xl border border-white/[0.08] bg-[#0d0d15] px-3.5 text-sm text-slate-200 outline-none transition focus:border-violet-400/50 focus:ring-2 focus:ring-violet-400/10"
                onChange={(event) => {
                  if (
                    generated &&
                    coverLetter !== generated.cover_letter &&
                    !window.confirm(
                      "Changing jobs will discard your current edits. Continue?",
                    )
                  ) {
                    return;
                  }
                  const jobId = event.target.value;
                  setSelectedJobId(jobId);
                  setSubject(
                    getSubject(safeJobs.find((job) => String(job?.id) === jobId)),
                  );
                  setGenerated(null);
                  setCoverLetter("");
                  setDraftResult(null);
                }}
                value={selectedJobId}
              >
                <option value="">Select a saved job</option>
                {jobs.map((job) => (
                  <option key={job.id} value={job.id}>
                    {job.title} · {job.company}
                    {job.location ? ` · ${job.location}` : ""}
                  </option>
                ))}
              </select>
              {selectedJob && (
                <span className="mt-2 flex items-center gap-1.5 text-[11px] text-slate-500">
                  <MapPin aria-hidden="true" size={12} />
                  {selectedJob.location || "Location not specified"}
                </span>
              )}
            </label>
          )}
        </article>
      </section>

      <div className="mt-5">
        <button
          className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl bg-violet-500 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-violet-950/25 transition hover:bg-violet-400 disabled:cursor-not-allowed disabled:opacity-45 sm:w-auto"
          disabled={!canGenerate}
          onClick={handleGenerate}
          type="button"
        >
          {generating ? (
            <LoaderCircle aria-hidden="true" className="animate-spin" size={17} />
          ) : (
            <Sparkles aria-hidden="true" size={17} />
          )}
          {generating ? "Generating…" : "Generate Cover Letter"}
        </button>
        {generating && (
          <span className="ml-3 text-xs text-slate-500" role="status">
            Drafting a letter based on your selected resume and job…
          </span>
        )}
      </div>

      {generated && (
        <section
          aria-label="Edit and save cover letter"
          className="mt-7 grid items-start gap-5 xl:grid-cols-[minmax(0,1.3fr)_minmax(300px,0.7fr)]"
        >
          <article className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-5 sm:p-6">
            <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-violet-300">
                  Generated for
                </p>
                <h2 className="mt-1.5 text-lg font-semibold text-white">
                  {generated.job_title}
                </h2>
                <p className="mt-1 text-sm text-slate-400">{generated.company}</p>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  className="inline-flex items-center gap-2 rounded-lg border border-white/[0.08] px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-white/[0.04] disabled:opacity-50"
                  disabled={!coverLetter}
                  onClick={handleCopy}
                  type="button"
                >
                  <Clipboard aria-hidden="true" size={14} />
                  Copy
                </button>
                <button
                  className="inline-flex items-center gap-2 rounded-lg border border-white/[0.08] px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-white/[0.04] disabled:opacity-50"
                  disabled={!coverLetter}
                  onClick={handleDownload}
                  type="button"
                >
                  <Download aria-hidden="true" size={14} />
                  Download
                </button>
                <button
                  className="inline-flex items-center gap-2 rounded-lg border border-violet-400/20 bg-violet-400/[0.06] px-3 py-2 text-xs font-medium text-violet-200 transition hover:bg-violet-400/[0.12] disabled:opacity-50"
                  disabled={generating}
                  onClick={() => {
                    if (
                      coverLetter !== generated.cover_letter &&
                      !window.confirm(
                        "Regenerating will replace your edits. Continue?",
                      )
                    ) {
                      return;
                    }
                    void handleGenerate();
                  }}
                  type="button"
                >
                  {generating ? (
                    <LoaderCircle
                      aria-hidden="true"
                      className="animate-spin"
                      size={14}
                    />
                  ) : (
                    <RefreshCw aria-hidden="true" size={14} />
                  )}
                  Regenerate
                </button>
              </div>
            </div>

            <label className="mt-5 block">
              <span className="mb-2 flex items-center justify-between text-xs font-medium text-slate-300">
                <span>Cover letter</span>
                <span className="font-normal text-slate-500">
                  {coverLetter.length.toLocaleString()} characters
                </span>
              </span>
              <textarea
                className="min-h-[360px] w-full resize-y rounded-xl border border-white/[0.08] bg-[#0d0d15] px-4 py-3 text-sm leading-7 text-slate-200 outline-none transition placeholder:text-slate-600 focus:border-violet-400/50 focus:ring-2 focus:ring-violet-400/10"
                onChange={(event) => updateCoverLetter(event.target.value)}
                value={coverLetter}
              />
            </label>
            <p className="mt-2 text-[11px] text-slate-500">
              Review the details for accuracy and edit the letter before creating a draft.
            </p>
          </article>

          <div className="space-y-5">
            <article className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="text-sm font-semibold text-slate-100">Gmail connection</h2>
                  <p className="mt-1 text-[11px] text-slate-500">
                    Drafts are saved to Gmail and are never sent automatically.
                  </p>
                </div>
                {gmailLoading ? (
                  <LoaderCircle
                    aria-label="Checking Gmail connection"
                    className="animate-spin text-slate-400"
                    size={17}
                  />
                ) : gmailStatus?.connected ? (
                  <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-emerald-400/10 px-2.5 py-1 text-[10px] font-medium text-emerald-300">
                    <Check aria-hidden="true" size={12} />
                    Gmail Connected
                  </span>
                ) : (
                  <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-amber-400/10 px-2.5 py-1 text-[10px] font-medium text-amber-200">
                    <AlertCircle aria-hidden="true" size={12} />
                    Not Connected
                  </span>
                )}
              </div>

              {gmailStatus?.connected && gmailStatus.connected_at && (
                <p className="mt-3 text-[11px] text-slate-500">
                  Connected{" "}
                  {new Date(gmailStatus.connected_at).toLocaleDateString()}
                </p>
              )}
              {gmailError && (
                <p className="mt-3 text-xs text-rose-200" role="alert">
                  {gmailError}
                </p>
              )}
              <div className="mt-4">
                {gmailStatus?.connected ? (
                  <button
                    className="text-xs text-slate-500 underline decoration-slate-700 underline-offset-4 hover:text-slate-300"
                    onClick={() => void refreshGmailStatus()}
                    type="button"
                  >
                    Refresh connection status
                  </button>
                ) : gmailError ? (
                  <button
                    className="text-xs font-medium text-violet-300 hover:text-violet-200"
                    onClick={() => void refreshGmailStatus()}
                    type="button"
                  >
                    Retry status check
                  </button>
                ) : (
                  <button
                    className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-white px-3.5 py-2 text-xs font-semibold text-slate-900 transition hover:bg-slate-200 disabled:cursor-wait disabled:opacity-60"
                    disabled={connectingGmail}
                    onClick={handleConnectGmail}
                    type="button"
                  >
                    {connectingGmail ? (
                      <LoaderCircle
                        aria-hidden="true"
                        className="animate-spin"
                        size={14}
                      />
                    ) : (
                      <Mail aria-hidden="true" size={14} />
                    )}
                    {connectingGmail ? "Connecting…" : "Connect Gmail"}
                  </button>
                )}
              </div>
            </article>

            <article className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-5">
              <div className="flex items-center gap-2">
                <Send aria-hidden="true" className="text-violet-300" size={15} />
                <h2 className="text-sm font-semibold text-slate-100">
                  Create a Gmail draft
                </h2>
              </div>
              <p className="mt-2 text-[11px] leading-5 text-slate-500">
                The edited cover letter is used as the email body. You can review
                it in Gmail before sending.
              </p>

              {!gmailStatus?.connected && (
                <p className="mt-4 rounded-lg border border-amber-400/15 bg-amber-400/[0.04] px-3 py-2 text-xs text-amber-100">
                  Connect Gmail before creating a draft.
                </p>
              )}

              <form className="mt-4 space-y-3" onSubmit={handleCreateDraft}>
                <div>
                  <label
                    className="mb-1.5 block text-[11px] font-medium text-slate-300"
                    htmlFor="draft-recipient"
                  >
                    Recipient email
                  </label>
                  <input
                    autoComplete="email"
                    className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0d0d15] px-3 text-sm text-slate-200 outline-none placeholder:text-slate-600 focus:border-violet-400/50 focus:ring-2 focus:ring-violet-400/10"
                    id="draft-recipient"
                    onChange={(event) => {
                      setRecipient(event.target.value);
                      setRecipientError("");
                      setDraftResult(null);
                    }}
                    placeholder="recruiter@example.com"
                    type="email"
                    value={recipient}
                  />
                  {(recipientError ||
                    (recipient && !recipientIsValid
                      ? "Enter a valid recipient email address."
                      : "")) && (
                    <p className="mt-1.5 text-[11px] text-rose-300" role="alert">
                      {recipientError ||
                        "Enter a valid recipient email address."}
                    </p>
                  )}
                </div>
                <div>
                  <label
                    className="mb-1.5 block text-[11px] font-medium text-slate-300"
                    htmlFor="draft-subject"
                  >
                    Subject
                  </label>
                  <input
                    className="min-h-10 w-full rounded-lg border border-white/[0.08] bg-[#0d0d15] px-3 text-sm text-slate-200 outline-none focus:border-violet-400/50 focus:ring-2 focus:ring-violet-400/10"
                    id="draft-subject"
                    maxLength={998}
                    onChange={(event) => {
                      setSubject(event.target.value);
                      setDraftResult(null);
                    }}
                    required
                    value={subject}
                  />
                </div>

                <button
                  className="inline-flex min-h-10 w-full items-center justify-center gap-2 rounded-lg bg-violet-500 px-4 py-2.5 text-xs font-semibold text-white transition hover:bg-violet-400 disabled:cursor-not-allowed disabled:opacity-45"
                  disabled={
                    !gmailStatus?.connected ||
                    !recipientIsValid ||
                    !subject.trim() ||
                    !coverLetter.trim() ||
                    creatingDraft
                  }
                  type="submit"
                >
                  {creatingDraft ? (
                    <LoaderCircle
                      aria-hidden="true"
                      className="animate-spin"
                      size={14}
                    />
                  ) : (
                    <Mail aria-hidden="true" size={14} />
                  )}
                  {creatingDraft ? "Creating draft…" : "Create Gmail Draft"}
                </button>
              </form>

              {draftResult && (
                <div
                  className="mt-4 rounded-xl border border-emerald-400/15 bg-emerald-400/[0.05] p-3"
                  role="status"
                >
                  <p className="flex items-center gap-2 text-xs font-medium text-emerald-200">
                    <CheckCircle2 aria-hidden="true" size={15} />
                    {draftResult.message}
                  </p>
                  <p className="mt-2 break-all text-[10px] text-slate-400">
                    Draft ID: {draftResult.draft_id}
                  </p>
                  <p className="mt-2 text-[10px] text-slate-500">
                    Saved as a Gmail draft. It has not been sent.
                  </p>
                  <a
                    className="mt-3 inline-flex items-center gap-1.5 text-[11px] font-medium text-violet-300 hover:text-violet-200"
                    href="https://mail.google.com/mail/u/0/#drafts"
                    rel="noreferrer"
                    target="_blank"
                  >
                    Open Gmail Drafts
                    <ExternalLink aria-hidden="true" size={12} />
                  </a>
                </div>
              )}
            </article>
          </div>
        </section>
      )}
    </>
  );
}
