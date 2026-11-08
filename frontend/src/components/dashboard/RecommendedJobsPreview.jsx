import {
  AlertCircle,
  ArrowRight,
  BriefcaseBusiness,
  LoaderCircle,
  Sparkles,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../../context/AuthContext.jsx";
import { getRecommendations } from "../../services/jobService.js";

function getError(error) {
  if (error?.response?.status === 404) {
    return error?.response?.data?.error?.code === "resume_not_found"
      ? "Upload a resume to get personalized job recommendations."
      : "Recommendations are not available for this resume.";
  }
  if (error?.response?.status === 422) {
    return "This resume has no extractable text. Upload a text-based PDF to continue.";
  }
  if (error?.response?.status === 429) {
    return "The AI service is rate limited or out of quota. Try again later.";
  }
  return "Could not load recommendations right now.";
}

export default function RecommendedJobsPreview() {
  const { user } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [requested, setRequested] = useState(false);
  const requestController = useRef(null);

  useEffect(
    () => () => requestController.current?.abort(),
    [],
  );

  const loadRecommendations = useCallback(async () => {
    requestController.current?.abort();
    const controller = new AbortController();
    requestController.current = controller;
    setRequested(true);
    setLoading(true);
    setError("");
    try {
      setData(
        await getRecommendations({
          userId: user?.id,
          limit: 3,
          signal: controller.signal,
        }),
      );
    } catch (requestError) {
      if (requestError?.code !== "ERR_CANCELED") {
        setError(getError(requestError));
      }
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, [user?.id]);

  return (
    <article className="min-w-0 rounded-2xl border border-white/[0.07] bg-[#11111a]">
      <div className="flex items-center justify-between gap-3 border-b border-white/[0.06] px-5 py-4">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-slate-100">
            Recommended jobs
          </h2>
          <p className="mt-1 text-[11px] text-slate-500">
            Matched against your primary resume
          </p>
        </div>
        <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-violet-400/10 text-violet-300">
          <Sparkles aria-hidden="true" size={15} />
        </span>
      </div>

      {loading ? (
        <div
          className="flex items-center justify-center gap-2 px-5 py-9 text-xs text-slate-500"
          role="status"
        >
          <LoaderCircle aria-hidden="true" className="animate-spin" size={14} />
          Matching saved jobs…
        </div>
      ) : error ? (
        <div className="px-5 py-6">
          <p className="flex items-start gap-2 text-xs leading-5 text-slate-400" role="alert">
            <AlertCircle aria-hidden="true" className="mt-0.5 shrink-0 text-amber-300" size={14} />
            {error}
          </p>
          <button
            className="mt-3 min-h-9 text-[11px] font-medium text-violet-300 hover:text-violet-200"
            onClick={() => void loadRecommendations()}
            type="button"
          >
            Retry recommendations
          </button>
        </div>
      ) : !requested ? (
        <div className="px-5 py-7 text-center">
          <p className="text-xs leading-5 text-slate-400">
            Generate a fresh match against your saved jobs. This makes an AI request.
          </p>
          <button
            className="mt-3 inline-flex min-h-10 items-center gap-2 rounded-lg bg-violet-500 px-3 text-[11px] font-semibold text-white hover:bg-violet-400"
            onClick={() => void loadRecommendations()}
            type="button"
          >
            <Sparkles aria-hidden="true" size={13} />
            Load recommendations
          </button>
        </div>
      ) : data?.total_jobs === 0 ? (
        <div className="px-5 py-7 text-center">
          <BriefcaseBusiness aria-hidden="true" className="mx-auto text-slate-600" size={20} />
          <p className="mt-2 text-xs text-slate-400">
            Save jobs in Job Search to see resume-based recommendations.
          </p>
          <Link
            className="mt-3 inline-flex min-h-9 items-center gap-1 text-[11px] text-violet-300 hover:text-violet-200"
            to="/job-search"
          >
            Browse saved jobs <ArrowRight aria-hidden="true" size={12} />
          </Link>
        </div>
      ) : data?.recommendations?.length ? (
        <>
          <div className="divide-y divide-white/[0.05]">
            {data.recommendations.slice(0, 3).map((job) => (
              <div
                className="flex min-w-0 items-center gap-3 px-5 py-3.5"
                key={job.job_id}
              >
                <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-violet-400/10 text-violet-300">
                  <BriefcaseBusiness aria-hidden="true" size={15} />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium text-slate-200">
                    {job.title}
                  </p>
                  <p className="mt-1 truncate text-[10px] text-slate-500">
                    {job.company}
                    {job.location ? ` · ${job.location}` : ""}
                  </p>
                  <Link
                    className="mt-1 inline-block min-h-6 text-[10px] text-violet-300 hover:text-violet-200"
                    to={`/job-recommendations?job_id=${job.job_id}`}
                  >
                    View details
                  </Link>
                </div>
                <span className="shrink-0 rounded-full bg-emerald-400/[0.08] px-2 py-1 text-[10px] font-semibold text-emerald-300">
                  {job.match_score}%
                </span>
              </div>
            ))}
          </div>
          <Link
            className="flex min-h-10 items-center justify-center gap-1 border-t border-white/[0.06] py-3 text-[10px] font-medium text-slate-400 hover:text-white"
            to="/job-recommendations"
          >
            View all recommendations <ArrowRight aria-hidden="true" size={13} />
          </Link>
        </>
      ) : (
        <div className="px-5 py-7 text-center text-xs text-slate-500">
          No valid job descriptions are available to evaluate.
        </div>
      )}
    </article>
  );
}
