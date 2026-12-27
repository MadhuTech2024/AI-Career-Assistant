import {
  Activity,
  AlertCircle,
  ArrowUp,
  Bot,
  BriefcaseBusiness,
  Check,
  ChevronDown,
  CircleHelp,
  Clock3,
  FileSearch,
  LoaderCircle,
  MessageSquareText,
  RotateCw,
  Sparkles,
  Square,
  Trash2,
  UserRound,
  WandSparkles,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import PageHeader from "../components/PageHeader.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { getJobs } from "../services/jobService.js";
import { getResumes } from "../services/resumeService.js";
import {
  checkAgentApi,
  getAgentErrorMessage,
  sendAgentMessage,
} from "../services/agentService.js";

const INITIAL_MESSAGE =
  "Hi! I can help you make progress on your career goals. Ask a general question, or select your resume or a saved job when you want me to use one of your career tools.";

const PROMPT_CATEGORIES = {
  "Resume & Career": [
    "Analyze my selected resume",
    "Recommend career paths based on my resume",
    "Help me improve my resume",
  ],
  "Job Search": [
    "Search my saved jobs for Python roles",
    "Find remote product design roles",
    "Match my selected resume to my selected job",
  ],
  "Interview Preparation": [
    "Help me prepare for a Python interview",
    "Prepare JavaScript interview questions",
    "Explain my ShopEasy project for an interview",
  ],
  "Skill Development": [
    "What skills should I build based on my resume?",
    "Create a 30-day job preparation plan",
  ],
  "Application Tracking": ["Summarize my application statuses"],
};

const TOOLS = [
  {
    name: "resume_analysis",
    title: "Resume analysis",
    description: "Analyze a resume you select.",
    icon: FileSearch,
  },
  {
    name: "career_recommendation",
    title: "Career recommendations",
    description: "Suggest roles and improvements from your resume.",
    icon: Sparkles,
  },
  {
    name: "saved_job_search",
    title: "Saved-job search",
    description: "Search jobs saved to your account.",
    icon: BriefcaseBusiness,
  },
  {
    name: "job_discovery",
    title: "Public job-board discovery",
    description:
      "Uses configured Greenhouse/Lever boards and may save matches to your jobs.",
    icon: Activity,
  },
  {
    name: "resume_matching",
    title: "Resume-to-job matching",
    description: "Compare a selected resume with a saved job.",
    icon: WandSparkles,
  },
  {
    name: "application_tracking",
    title: "Application tracking",
    description: "Summarize your saved application statuses.",
    icon: Clock3,
  },
];

const toolTitles = Object.fromEntries(
  TOOLS.map(({ name, title }) => [name, title]),
);

function createWelcomeMessage() {
  return {
    id: "welcome",
    role: "assistant",
    content: INITIAL_MESSAGE,
    createdAt: new Date(),
    isWelcome: true,
  };
}

function formatTime(date) {
  return new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

function asStringList(value) {
  return Array.isArray(value)
    ? value.filter((item) => typeof item === "string" && item.trim()).slice(0, 6)
    : [];
}

function HighlightList({ title, values }) {
  const items = asStringList(values);
  if (!items.length) return null;

  return (
    <div className="mt-3">
      <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-wide text-slate-400">
        {title}
      </p>
      <ul className="space-y-1">
        {items.map((item, index) => (
          <li
            className="break-words text-[11px] leading-5 text-slate-300"
            key={`${title}-${index}`}
          >
            <span aria-hidden="true" className="mr-2 text-violet-300">
              ·
            </span>
            {item}
          </li>
        ))}
      </ul>
    </div>
  );
}

function ToolResult({ tool, result }) {
  if (!tool) return null;
  const analysis =
    result?.analysis && typeof result.analysis === "object"
      ? result.analysis
      : result;
  const score =
    typeof result?.match_score === "number"
      ? result.match_score
      : typeof analysis?.overall_score === "number"
        ? analysis.overall_score
        : null;

  return (
    <section
      aria-label={`${toolTitles[tool] || "Career"} action result`}
      className="mt-3 rounded-xl border border-white/[0.07] bg-black/15 p-3"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold text-violet-200">
          <Check aria-hidden="true" size={12} />
          {toolTitles[tool] || "Career action"} · completed
        </span>
        {score !== null && (
          <span className="rounded-full bg-violet-400/10 px-2 py-0.5 text-[10px] text-violet-200">
            {tool === "resume_matching" ? "Match" : "Resume"} score: {score}
            {tool === "resume_matching" ? "%" : "/100"}
          </span>
        )}
      </div>

      {tool === "resume_analysis" && (
        <>
          <HighlightList
            title="Technical skills"
            values={analysis?.technical_skills}
          />
          <HighlightList title="Strengths" values={analysis?.strengths} />
          <HighlightList
            title="Improvement recommendations"
            values={analysis?.improvement_recommendations}
          />
          <HighlightList
            title="Suggested roles"
            values={analysis?.suggested_job_roles}
          />
        </>
      )}

      {tool === "career_recommendation" && (
        <>
          <HighlightList
            title="Suggested roles"
            values={result?.suggested_job_roles}
          />
          <HighlightList title="Strengths" values={result?.strengths} />
          <HighlightList
            title="Improvement recommendations"
            values={result?.improvement_recommendations}
          />
        </>
      )}

      {tool === "resume_matching" && (
        <>
          <HighlightList
            title="Matching skills"
            values={result?.matching_skills}
          />
          <HighlightList title="Missing skills" values={result?.missing_skills} />
          <HighlightList
            title="Relevant experience"
            values={result?.relevant_experience}
          />
          <HighlightList title="Recommendations" values={result?.recommendations} />
        </>
      )}

      {tool === "saved_job_search" && (
        <div className="mt-2 space-y-2">
          <p className="text-[10px] text-slate-400">
            {typeof result?.total === "number"
              ? `${result.total} saved job${result.total === 1 ? "" : "s"} matched`
              : "Saved-job search results"}
          </p>
          {Array.isArray(result?.jobs) &&
            result.jobs.slice(0, 5).map((job) => (
              <div
                className="break-words text-[11px] leading-5 text-slate-300"
                key={job.id}
              >
                <span className="font-medium text-slate-200">{job.title}</span>
                {job.company ? ` · ${job.company}` : ""}
                {job.location ? ` · ${job.location}` : ""}
                {job.application_status ? ` · ${job.application_status}` : ""}
              </div>
            ))}
        </div>
      )}

      {tool === "job_discovery" && (
        <>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-slate-400">
            {[
              ["Found", result?.discovered_count],
              ["Passed filters", result?.filtered_count],
              ["Saved", result?.saved_count],
              ["Duplicates skipped", result?.duplicate_count],
            ]
              .filter(([, value]) => typeof value === "number")
              .map(([label, value]) => (
                <span key={label}>
                  {label}: <span className="text-slate-200">{value}</span>
                </span>
              ))}
            {result?.status === "source_unconfigured" && (
              <span className="text-amber-200">
                No approved public job boards are configured.
              </span>
            )}
            {result?.status === "failed" && (
              <span className="text-rose-200">
                Public job sources could not be reached right now.
              </span>
            )}
          </div>
          {Array.isArray(result?.results) && result.results.length > 0 && (
            <div className="mt-3 space-y-2 border-t border-white/[0.05] pt-3">
              {result.results.slice(0, 5).map((job, index) => (
                <div
                  className="break-words text-[11px] leading-5 text-slate-300"
                  key={job.saved_job_id || `${job.title}-${index}`}
                >
                  <div>
                    <span className="font-medium text-slate-200">
                      {job.title}
                    </span>
                    {job.company ? ` · ${job.company}` : ""}
                    {job.location ? ` · ${job.location}` : ""}
                    {typeof job.match_score === "number"
                      ? ` · ${job.match_score}% match`
                      : ""}
                    {job.provider ? ` · ${job.provider}` : ""}
                    {job.saved_job_id
                      ? job.duplicate
                        ? " · already saved"
                        : " · saved to your jobs"
                      : ""}
                  </div>
                  {Array.isArray(job.missing_skills) && job.missing_skills.length > 0 && (
                    <p className="text-[10px] text-amber-200/80">
                      Missing skills: {job.missing_skills.slice(0, 6).join(", ")}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {tool === "application_tracking" && (
        <div className="mt-2 space-y-2">
          {typeof result?.total_returned === "number" && (
            <p className="text-[10px] text-slate-400">
              Retrieved {result.total_returned} application
              {result.total_returned === 1 ? "" : "s"}
            </p>
          )}
          {Array.isArray(result?.applications) &&
            result.applications.slice(0, 8).map((application) => (
              <div
                className="break-words text-[11px] leading-5 text-slate-300"
                key={application.id}
              >
                <span className="font-medium text-slate-200">
                  {application.job?.title || "Saved application"}
                </span>
                {application.job?.company
                  ? ` · ${application.job.company}`
                  : ""}
                {application.status ? ` · ${application.status}` : ""}
              </div>
            ))}
        </div>
      )}
    </section>
  );
}

const CHAT_HISTORY_PREFIX = "aca:agent-chat:";
const MAX_PERSISTED_MESSAGES = 50;

function loadSavedMessages(userId) {
  if (!userId || typeof window === "undefined") return [createWelcomeMessage()];
  try {
    const raw = window.localStorage.getItem(`${CHAT_HISTORY_PREFIX}${userId}`);
    if (!raw) return [createWelcomeMessage()];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed) || parsed.length === 0) {
      return [createWelcomeMessage()];
    }
    const restored = parsed
      .filter(
        (item) =>
          item &&
          typeof item.content === "string" &&
          (item.role === "user" || item.role === "assistant"),
      )
      .slice(-MAX_PERSISTED_MESSAGES)
      .map((item) => ({
        ...item,
        createdAt: item.createdAt ? new Date(item.createdAt) : new Date(),
      }));
    return restored.length ? restored : [createWelcomeMessage()];
  } catch {
    return [createWelcomeMessage()];
  }
}

export default function AgentPage() {
  const { user } = useAuth();
  const [messages, setMessages] = useState(() => loadSavedMessages(user?.id));
  const [draft, setDraft] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [apiStatus, setApiStatus] = useState("checking");
  const [resourcesLoading, setResourcesLoading] = useState(true);
  const [resourcesError, setResourcesError] = useState("");
  const [resumes, setResumes] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [resumeId, setResumeId] = useState("");
  const [jobId, setJobId] = useState("");
  const [activeCategory, setActiveCategory] = useState(
    Object.keys(PROMPT_CATEGORIES)[0],
  );
  const messageListRef = useRef(null);
  const messageInputRef = useRef(null);
  const activeRequestRef = useRef(null);
  const requestIdRef = useRef(0);
  const messageIdRef = useRef(0);
  const sendingRef = useRef(false);

  const makeMessage = useCallback((role, content, extra = {}) => {
    messageIdRef.current += 1;
    return {
      id: `${Date.now()}-${messageIdRef.current}`,
      role,
      content,
      createdAt: new Date(),
      ...extra,
    };
  }, []);

  const loadResources = useCallback(async (signal) => {
    setResourcesLoading(true);
    setResourcesError("");
    const [resumeResult, jobResult] = await Promise.allSettled([
      getResumes({ signal }),
      getJobs({ signal }),
    ]);
    if (signal?.aborted) return;

    if (resumeResult.status === "fulfilled") {
      setResumes(resumeResult.value);
      setResumeId((current) => {
        if (resumeResult.value.some((resume) => String(resume.id) === current)) {
          return current;
        }
        const primary = resumeResult.value.find((resume) => resume.is_primary);
        return primary
          ? String(primary.id)
          : resumeResult.value.length
            ? String(resumeResult.value[0].id)
            : "";
      });
    } else {
      setResumes([]);
      setResourcesError("Your resumes could not be loaded.");
    }
    if (jobResult.status === "fulfilled") {
      setJobs(jobResult.value);
    } else {
      setJobs([]);
      setResourcesError((current) =>
        current
          ? `${current} Saved jobs could not be loaded.`
          : "Your saved jobs could not be loaded.",
      );
    }
    setResourcesLoading(false);
  }, []);

  const checkConnection = useCallback(async (signal) => {
    setApiStatus("checking");
    try {
      const status = await checkAgentApi({ signal });
      if (!signal?.aborted) {
        setApiStatus(status?.configured === false ? "unconfigured" : "reachable");
      }
    } catch {
      if (!signal?.aborted) setApiStatus("unavailable");
    }
  }, []);

  useEffect(() => {
    setMessages(loadSavedMessages(user?.id));
  }, [user?.id]);

  useEffect(() => {
    if (!user?.id || typeof window === "undefined") return;
    try {
      const toSave = messages
        .filter((msg) => !msg.isError)
        .slice(-MAX_PERSISTED_MESSAGES)
        .map((msg) => ({
          id: msg.id,
          role: msg.role,
          content: msg.content,
          isWelcome: msg.isWelcome,
          toolsUsed: msg.toolsUsed,
          structuredResults: msg.structuredResults,
          createdAt:
            msg.createdAt instanceof Date
              ? msg.createdAt.toISOString()
              : new Date().toISOString(),
        }));
      window.localStorage.setItem(
        `${CHAT_HISTORY_PREFIX}${user.id}`,
        JSON.stringify(toSave),
      );
    } catch {
      // Ignore storage quota or private-browsing failures.
    }
  }, [messages, user?.id]);

  useEffect(() => {
    const controller = new AbortController();
    void loadResources(controller.signal);
    void checkConnection(controller.signal);
    return () => {
      controller.abort();
      activeRequestRef.current?.abort();
    };
  }, [checkConnection, loadResources]);

  useEffect(() => {
    messageListRef.current?.scrollTo({
      top: messageListRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [isSending, messages]);

  const getContext = useCallback(() => {
    return messages
      .filter((message) => !message.isWelcome && !message.isError)
      .slice(-8)
      .map((message) => ({
        role: message.role,
        content: message.content.slice(0, 1000),
      }));
  }, [messages]);

  const sendMessage = useCallback(
    async (rawMessage, options = {}) => {
      const message = rawMessage.trim();
      if (!message || sendingRef.current) return;

      const context = options.context ?? getContext();
      if (!options.retryMessageId) {
        setMessages((current) => [...current, makeMessage("user", message)]);
      }
      sendingRef.current = true;
      setIsSending(true);

      const controller = new AbortController();
      const requestId = ++requestIdRef.current;
      activeRequestRef.current = controller;
      const payload = {
        message,
        conversation_context: context,
        ...(resumeId ? { resume_id: Number(resumeId) } : {}),
        ...(jobId ? { job_id: Number(jobId) } : {}),
      };

      try {
        const response = await sendAgentMessage(payload, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        setApiStatus("reachable");
        setMessages((current) => [
          ...current,
          makeMessage("assistant", response.assistant_message, {
            toolsUsed: response.tools_used,
            structuredResults: response.structured_results,
          }),
        ]);
      } catch (error) {
        if (controller.signal.aborted) return;
        const errorMessage = getAgentErrorMessage(error);
        setMessages((current) => [
          ...current,
          makeMessage("assistant", errorMessage, {
            isError: true,
            retryRequest: { message, context },
          }),
        ]);
      } finally {
        if (requestId === requestIdRef.current) {
          activeRequestRef.current = null;
          sendingRef.current = false;
          setIsSending(false);
        }
      }
    },
    [getContext, jobId, makeMessage, resumeId],
  );

  function handleSubmit(event) {
    event.preventDefault();
    const message = draft;
    if (!message.trim() || sendingRef.current) return;
    setDraft("");
    void sendMessage(message);
  }

  function handleInputKeyDown(event) {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  function handleStop() {
    const controller = activeRequestRef.current;
    if (!controller) {
      sendingRef.current = false;
      setIsSending(false);
      return;
    }
    requestIdRef.current += 1;
    controller.abort();
    activeRequestRef.current = null;
    sendingRef.current = false;
    setIsSending(false);
    setMessages((current) => [
      ...current,
      makeMessage(
        "assistant",
        "The request was stopped in this browser. The backend may continue processing it.",
      ),
    ]);
  }

  function handleClearConversation() {
    if (sendingRef.current) return;
    if (user?.id && typeof window !== "undefined") {
      try {
        window.localStorage.removeItem(`${CHAT_HISTORY_PREFIX}${user.id}`);
      } catch {
        // Ignore storage errors.
      }
    }
    setMessages([createWelcomeMessage()]);
  }

  function handleRetry(request, errorMessageId) {
    if (!request || sendingRef.current) return;
    setMessages((current) =>
      current.filter((message) => message.id !== errorMessageId),
    );
    void sendMessage(request.message, {
      context: request.context,
      retryMessageId: errorMessageId,
    });
  }

  function handleSuggestion(prompt) {
    setDraft(prompt);
    messageInputRef.current?.focus();
  }

  const connectionLabel = {
    checking: "Checking AI…",
    reachable: "Gemini AI ready",
    unconfigured: "GEMINI_API_KEY missing",
    unavailable: "Backend unavailable",
  }[apiStatus];

  return (
    <>
      <PageHeader
        action={
          <div
            aria-live="polite"
            className={`inline-flex w-fit items-center gap-2 rounded-lg border px-3 py-2 text-[10px] ${
              apiStatus === "reachable"
                ? "border-emerald-400/15 bg-emerald-400/[0.06] text-emerald-300"
                : apiStatus === "unavailable"
                  ? "border-amber-400/20 bg-amber-400/[0.06] text-amber-200"
                  : "border-white/[0.08] bg-white/[0.03] text-slate-400"
            }`}
            role="status"
          >
            {apiStatus === "checking" ? (
              <LoaderCircle aria-hidden="true" className="animate-spin" size={13} />
            ) : apiStatus === "unavailable" || apiStatus === "unconfigured" ? (
              <AlertCircle aria-hidden="true" size={13} />
            ) : (
              <span
                aria-hidden="true"
                className="size-1.5 rounded-full bg-emerald-400"
              />
            )}
            {connectionLabel}
          </div>
        }
        description="Get resume-aware career guidance, search your saved jobs, and review your application progress."
        eyebrow="Your career copilot"
        title="AI Career Assistant"
      />

      <div className="grid min-w-0 gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(270px,0.75fr)]">
        <section className="min-w-0 overflow-hidden rounded-2xl border border-white/[0.07] bg-[#11111a]">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.06] px-4 py-4 sm:px-5">
            <div className="flex min-w-0 items-center gap-3">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-violet-400/10 text-violet-200">
                <Bot aria-hidden="true" size={18} />
              </span>
              <div className="min-w-0">
                <h2 className="text-sm font-semibold text-slate-100">
                  Career chat
                </h2>
                <p className="mt-0.5 text-[10px] text-slate-500">
                  History saved for your account in this browser
                </p>
              </div>
            </div>
            <button
              className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-2 text-[10px] text-slate-400 transition hover:bg-white/[0.05] hover:text-slate-200 disabled:cursor-not-allowed disabled:opacity-40"
              disabled={isSending || messages.length <= 1}
              onClick={handleClearConversation}
              type="button"
            >
              <Trash2 aria-hidden="true" size={13} />
              Clear chat
            </button>
          </div>

          <div className="grid gap-3 border-b border-white/[0.06] px-4 py-3 sm:grid-cols-2 sm:px-5">
            <label className="min-w-0">
              <span className="mb-1.5 block text-[10px] font-medium text-slate-400">
                Resume for resume tools
              </span>
              <span className="relative block">
                <select
                  className="min-h-10 w-full appearance-none rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 pr-9 text-xs text-slate-200 outline-none focus:border-violet-400/40 disabled:opacity-60"
                  disabled={resourcesLoading}
                  onChange={(event) => setResumeId(event.target.value)}
                  value={resumeId}
                >
                  <option value="">No resume selected</option>
                  {resumes.map((resume) => (
                    <option key={resume.id} value={resume.id}>
                      {resume.file_name}
                    </option>
                  ))}
                </select>
                <ChevronDown
                  aria-hidden="true"
                  className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-slate-500"
                  size={14}
                />
              </span>
            </label>
            <label className="min-w-0">
              <span className="mb-1.5 block text-[10px] font-medium text-slate-400">
                Saved job for matching
              </span>
              <span className="relative block">
                <select
                  className="min-h-10 w-full appearance-none rounded-lg border border-white/[0.08] bg-[#0b0b12] px-3 pr-9 text-xs text-slate-200 outline-none focus:border-violet-400/40 disabled:opacity-60"
                  disabled={resourcesLoading}
                  onChange={(event) => setJobId(event.target.value)}
                  value={jobId}
                >
                  <option value="">No job selected</option>
                  {jobs.map((job) => (
                    <option key={job.id} value={job.id}>
                      {job.title} · {job.company}
                    </option>
                  ))}
                </select>
                <ChevronDown
                  aria-hidden="true"
                  className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-slate-500"
                  size={14}
                />
              </span>
            </label>
            {resourcesError && (
              <div
                className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-amber-200 sm:col-span-2"
                role="status"
              >
                <span>{resourcesError}</span>
                <button
                  className="inline-flex items-center gap-1 text-amber-100 hover:text-white"
                  onClick={() => void loadResources()}
                  type="button"
                >
                  <RotateCw aria-hidden="true" size={11} />
                  Retry loading
                </button>
              </div>
            )}
            {!resourcesLoading && !resourcesError && !resumes.length && (
              <p className="text-[10px] text-slate-500 sm:col-span-2">
                No uploaded resume found. Resume analysis, resume matching, and
                resume-based recommendations need a resume you own.
              </p>
            )}
          </div>

          <div
            aria-label="Conversation"
            aria-live="polite"
            className="max-h-[58vh] min-h-[330px] space-y-5 overflow-y-auto overscroll-contain px-4 py-5 sm:min-h-[400px] sm:px-5"
            ref={messageListRef}
            role="log"
          >
            {messages.map((message) => {
              const isUser = message.role === "user";
              return (
                <article
                  className={`flex min-w-0 gap-2.5 sm:gap-3 ${
                    isUser ? "flex-row-reverse" : ""
                  }`}
                  key={message.id}
                >
                  <span
                    aria-hidden="true"
                    className={`flex size-8 shrink-0 items-center justify-center rounded-full ${
                      isUser
                        ? "bg-indigo-400/15 text-indigo-200"
                        : "bg-violet-400/15 text-violet-200"
                    }`}
                  >
                    {isUser ? (
                      <UserRound size={15} />
                    ) : (
                      <Bot size={16} />
                    )}
                  </span>
                  <div
                    className={`min-w-0 max-w-[88%] ${
                      isUser ? "text-right" : ""
                    }`}
                  >
                    <div className="mb-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[9px] text-slate-500">
                      <span className="font-medium text-slate-300">
                        {isUser ? "You" : "Career Assistant"}
                      </span>
                      <time dateTime={message.createdAt.toISOString()}>
                        {formatTime(message.createdAt)}
                      </time>
                    </div>
                    <div
                      className={`inline-block max-w-full rounded-2xl px-3.5 py-3 text-left text-xs leading-6 sm:px-4 ${
                        isUser
                          ? "rounded-tr-sm bg-violet-500/15 text-violet-50"
                          : message.isError
                            ? "rounded-tl-sm border border-amber-400/15 bg-amber-400/[0.05] text-amber-100"
                            : "rounded-tl-sm border border-white/[0.06] bg-[#171721] text-slate-200"
                      }`}
                    >
                      <p className="whitespace-pre-wrap break-words">
                        {message.content}
                      </p>
                      {message.toolsUsed?.map((tool, index) => (
                        <ToolResult
                          key={`${message.id}-${tool}`}
                          result={message.structuredResults?.[index]}
                          tool={tool}
                        />
                      ))}
                      {message.isError && message.retryRequest && (
                        <button
                          className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-amber-200/15 px-2.5 py-1.5 text-[10px] font-medium text-amber-100 transition hover:bg-amber-200/10 disabled:opacity-50"
                          disabled={isSending}
                          onClick={() =>
                            handleRetry(message.retryRequest, message.id)
                          }
                          type="button"
                        >
                          <RotateCw aria-hidden="true" size={12} />
                          Retry request
                        </button>
                      )}
                    </div>
                  </div>
                </article>
              );
            })}
            {isSending && (
              <div className="flex items-center gap-3 pl-10" role="status">
                <span className="flex items-center gap-1 rounded-xl border border-white/[0.06] bg-[#171721] px-3 py-2.5">
                  <span className="size-1.5 animate-pulse rounded-full bg-violet-300" />
                  <span className="size-1.5 animate-pulse rounded-full bg-violet-300 [animation-delay:150ms]" />
                  <span className="size-1.5 animate-pulse rounded-full bg-violet-300 [animation-delay:300ms]" />
                </span>
                <span className="text-[10px] text-slate-500">
                  Checking your request…
                </span>
              </div>
            )}
            <div aria-hidden="true" />
          </div>

          {apiStatus === "unavailable" && (
            <div className="mx-4 mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-400/15 bg-amber-400/[0.05] px-3 py-2.5 text-[10px] text-amber-100 sm:mx-5">
              <span>The backend API could not be reached.</span>
              <button
                className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 hover:bg-white/[0.06]"
                onClick={() => void checkConnection()}
                type="button"
              >
                <RotateCw aria-hidden="true" size={12} />
                Check again
              </button>
            </div>
          )}

          <form
            className="border-t border-white/[0.06] p-3 sm:p-4"
            onSubmit={handleSubmit}
          >
            <label className="sr-only" htmlFor="agent-message">
              Message the AI Career Assistant
            </label>
            <div className="rounded-xl border border-white/[0.08] bg-[#0b0b12] p-2 focus-within:border-violet-400/35">
              <textarea
                className="max-h-40 min-h-[72px] w-full resize-y bg-transparent px-2 py-1.5 text-xs leading-6 text-slate-200 outline-none placeholder:text-slate-600"
                maxLength={2000}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={handleInputKeyDown}
                placeholder="Ask a career question… (Enter to send, Shift + Enter for a new line)"
                ref={messageInputRef}
                value={draft}
              />
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.05] px-1 pt-2">
                <span className="text-[9px] text-slate-600">
                  {draft.length}/2,000 · Recent messages may be sent as context.
                </span>
                {isSending ? (
                  <button
                    aria-label="Stop waiting for the assistant response"
                    className="inline-flex min-h-9 items-center gap-2 rounded-lg border border-amber-300/15 px-3 text-[10px] font-semibold text-amber-100 transition hover:bg-amber-300/10"
                    onClick={handleStop}
                    type="button"
                  >
                    <Square aria-hidden="true" size={11} fill="currentColor" />
                    Stop
                  </button>
                ) : (
                  <button
                    aria-label="Send message"
                    className="inline-flex min-h-9 items-center gap-2 rounded-lg bg-violet-500 px-3.5 text-[10px] font-semibold text-white transition hover:bg-violet-400 disabled:cursor-not-allowed disabled:opacity-40"
                    disabled={!draft.trim()}
                    type="submit"
                  >
                    <ArrowUp aria-hidden="true" size={14} />
                    Send
                  </button>
                )}
              </div>
            </div>
          </form>
        </section>

        <aside className="min-w-0 space-y-5">
          <section className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 sm:p-5">
            <div className="flex items-center gap-2">
              <MessageSquareText
                aria-hidden="true"
                className="text-violet-300"
                size={16}
              />
              <h2 className="text-sm font-semibold text-slate-100">
                Suggested prompts
              </h2>
            </div>
            <p className="mt-1 text-[10px] leading-5 text-slate-500">
              Choose a category, then click a prompt to fill the message box.
            </p>
            <div
              aria-label="Suggested prompt categories"
              className="mt-4 flex gap-1.5 overflow-x-auto pb-1"
            >
              {Object.keys(PROMPT_CATEGORIES).map((category) => (
                <button
                  aria-pressed={activeCategory === category}
                  className={`shrink-0 rounded-lg px-2.5 py-2 text-[9px] font-medium transition ${
                    activeCategory === category
                      ? "bg-violet-400/15 text-violet-200"
                      : "bg-white/[0.03] text-slate-500 hover:text-slate-200"
                  }`}
                  key={category}
                  onClick={() => setActiveCategory(category)}
                  type="button"
                >
                  {category}
                </button>
              ))}
            </div>
            <div className="mt-3 space-y-2">
              {PROMPT_CATEGORIES[activeCategory].map((prompt) => (
                <button
                  className="flex w-full min-w-0 items-start justify-between gap-3 rounded-xl border border-white/[0.06] px-3 py-3 text-left text-[10px] leading-5 text-slate-300 transition hover:border-violet-400/20 hover:bg-violet-400/[0.04] hover:text-white"
                  key={prompt}
                  onClick={() => handleSuggestion(prompt)}
                  type="button"
                >
                  <span className="min-w-0 break-words">{prompt}</span>
                  <ArrowUp
                    aria-hidden="true"
                    className="mt-1 shrink-0 rotate-45 text-slate-600"
                    size={12}
                  />
                </button>
              ))}
            </div>
            {activeCategory === "Job Search" && (
              <p className="mt-3 flex items-start gap-1.5 text-[9px] leading-4 text-slate-500">
                <CircleHelp
                  aria-hidden="true"
                  className="mt-0.5 shrink-0"
                  size={11}
                />
                Public-board discovery runs only on configured approved sources
                and can save matching jobs to your account.
              </p>
            )}
          </section>

          <section className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-4 sm:p-5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-100">
                Available career actions
              </h2>
              <span className="text-[9px] text-slate-600">Agent capabilities</span>
            </div>
            <div className="mt-3 divide-y divide-white/[0.05]">
              {TOOLS.map(({ name, title, description, icon: Icon }) => (
                <div className="flex min-w-0 items-start gap-3 py-3" key={name}>
                  <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-violet-400/[0.08] text-violet-300">
                    <Icon aria-hidden="true" size={15} />
                  </span>
                  <div className="min-w-0">
                    <p className="text-[10px] font-medium text-slate-200">
                      {title}
                    </p>
                    <p className="mt-0.5 break-words text-[9px] leading-4 text-slate-500">
                      {description}
                    </p>
                  </div>
                </div>
              ))}
            </div>
            <p className="mt-3 border-t border-white/[0.05] pt-3 text-[9px] leading-4 text-slate-600">
              A result appears here only after the backend confirms execution.
              The agent can run at most one listed action per request. It cannot
              apply to jobs, send email, execute code, or run SQL.
            </p>
          </section>
        </aside>
      </div>
    </>
  );
}
