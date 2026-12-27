import {
  AlertCircle,
  CheckCircle2,
  Download,
  Eye,
  FileText,
  GitBranch,
  LoaderCircle,
  RefreshCw,
  Sparkles,
  Star,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useBlocker } from "react-router-dom";
import PageHeader from "../components/PageHeader.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import ResumeAnalysisResults from "../components/resume/ResumeAnalysisResults.jsx";
import {
  analyzeResume,
  deleteResume,
  getResumeAnalyses,
  getResumeById,
  getResumeFile,
  getResumes,
  setPrimaryResume,
  updateResumeTechnicalSkills,
  uploadResume,
} from "../services/resumeService.js";

const MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024;
const MAX_FILE_SIZE_LABEL = "5 MiB";

function friendlyError(error, operation) {
  if (error?.code === "ERR_CANCELED" || error?.name === "CanceledError") {
    return "The request was canceled.";
  }
  if (error?.code === "ECONNABORTED" || error?.code === "ETIMEDOUT") {
    return operation === "analysis"
      ? "Analysis took too long. Your resume is still selected; try again."
      : "The request took too long. Check your connection and try again.";
  }

  const status = error?.response?.status;
  const code =
    error?.response?.data?.error?.code ||
    error?.response?.data?.detail?.code;
  const serverMessage =
    error?.response?.data?.error?.message ||
    error?.response?.data?.detail?.message;

  if (status === 401) return "Your session expired. Sign in again to continue.";
  if (status === 403) return "You don’t have permission to access this resume.";
  if (code === "resume_file_unavailable") {
    return "The stored PDF file for this resume is unavailable. Please upload it again.";
  }
  if (status === 404) return "This resume could not be found. Refresh the library.";
  if (status === 413 || code === "file_too_large") {
    return `This file exceeds the ${MAX_FILE_SIZE_LABEL} upload limit.`;
  }
  if (
    status === 415 ||
    code === "unsupported_file_type" ||
    code === "unsupported_media_type" ||
    code === "invalid_pdf_signature"
  ) {
    return "Only valid PDF files are supported.";
  }
  if (code === "encrypted_pdf") {
    return "This PDF is password-protected. Remove the password and try again.";
  }
  if (code === "invalid_pdf") {
    return "The PDF is damaged or could not be read. Try another copy.";
  }
  if (code === "empty_resume_text") {
    return "No selectable text was found in this PDF. Scanned PDFs cannot be analyzed.";
  }
  if (code === "ai_response_blocked") {
    return "The AI provider blocked this request. Check the resume content and retry.";
  }
  if (status === 422) {
    return "The PDF could not be processed. Check that it is readable and try again.";
  }
  if (status === 429 || code === "ai_rate_limited") {
    return serverMessage || "AI analysis is temporarily rate limited. Wait a moment and try again.";
  }
  if (code === "ai_invalid_api_key") {
    return "The backend Gemini API key was rejected. Verify GEMINI_API_KEY in server settings.";
  }
  if (code === "ai_model_unavailable") {
    return "The configured Gemini model is unavailable to the backend project.";
  }
  if (code === "ai_provider_access_denied") {
    return "Gemini denied access for the configured API key. Verify key permissions.";
  }
  if (code === "ai_service_unavailable") {
    return serverMessage || "AI analysis is not configured on the backend server.";
  }
  if (status === 504 || code === "ai_provider_timeout") {
    return "The AI provider timed out while analyzing this resume. Please retry.";
  }
  if (code === "ai_provider_unavailable") {
    return "Gemini is temporarily unavailable. Please retry shortly.";
  }
  if (code === "invalid_ai_response") {
    return "The AI provider returned an invalid analysis response. Please retry.";
  }
  if (code === "resume_storage_unavailable" || code === "database_unavailable") {
    return serverMessage || "Storage is temporarily unavailable. Please try again later.";
  }
  if (status === 502) {
    return "The AI provider could not analyze this resume right now. Please try again.";
  }
  if (status >= 500) {
    return "The server could not complete this request. Please try again.";
  }
  if (error?.response) {
    return "The request could not be completed. Refresh the page and retry.";
  }
  return "Could not reach the server. Check your connection and try again.";
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return "Unknown size";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Date unavailable" : date.toLocaleString();
}

function validateFile(file) {
  if (!file) return "Choose a PDF file to upload.";
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    return "Choose a file with the .pdf extension.";
  }
  if (file.type !== "application/pdf") {
    return "The selected file must be recognized as a PDF.";
  }
  if (file.size === 0) return "The selected file is empty.";
  if (file.size > MAX_FILE_SIZE_BYTES) {
    return `The selected file is larger than ${MAX_FILE_SIZE_LABEL}.`;
  }
  return "";
}

function LoadingSkeleton() {
  return (
    <div aria-label="Loading resumes" className="space-y-3" role="status">
      {[1, 2, 3].map((item) => (
        <div
          className="animate-pulse rounded-2xl border border-white/[0.06] bg-[#11111a] p-4"
          key={item}
        >
          <div className="h-4 w-2/5 rounded bg-white/[0.08]" />
          <div className="mt-3 h-3 w-1/4 rounded bg-white/[0.05]" />
          <div className="mt-4 h-8 w-40 rounded bg-white/[0.05]" />
        </div>
      ))}
      <span className="sr-only">Loading your resume library…</span>
    </div>
  );
}

export default function ResumeAnalyzerPage() {
  const { user } = useAuth();
  const inputRef = useRef(null);
  const uploadControllerRef = useRef(null);
  const analysisControllerRef = useRef(null);
  const resultsRef = useRef(null);
  const [resumes, setResumes] = useState([]);
  const [selectedResumeId, setSelectedResumeId] = useState(null);
  const [file, setFile] = useState(null);
  const [isDragging, setIsDragging] = useState(false);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadError, setUploadError] = useState("");
  const [uploadNotice, setUploadNotice] = useState("");
  const [analysis, setAnalysis] = useState(null);
  const [analysisResumeId, setAnalysisResumeId] = useState(null);
  const [analysisRecordId, setAnalysisRecordId] = useState(null);
  const [analysisFileName, setAnalysisFileName] = useState("");
  const [analysisDate, setAnalysisDate] = useState(null);
  const [analysisHistory, setAnalysisHistory] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState("");
  const [historyReloadKey, setHistoryReloadKey] = useState(0);
  const [compareLeftId, setCompareLeftId] = useState("");
  const [compareRightId, setCompareRightId] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const [analysisError, setAnalysisError] = useState("");
  const [details, setDetails] = useState(null);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const [detailsLoadingId, setDetailsLoadingId] = useState(null);
  const [detailsError, setDetailsError] = useState("");
  const [deletingResumeId, setDeletingResumeId] = useState(null);
  const [fileActionResumeId, setFileActionResumeId] = useState(null);
  const [uploadVersionOfId, setUploadVersionOfId] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [previewFileName, setPreviewFileName] = useState("");
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      (uploading || analyzing) &&
      currentLocation.pathname !== nextLocation.pathname,
  );

  const selectedResume =
    resumes.find((resume) => resume.id === selectedResumeId) || null;
  const comparedLeft = analysisHistory.find(
    (record) => String(record.id) === compareLeftId,
  );
  const comparedRight = analysisHistory.find(
    (record) => String(record.id) === compareRightId,
  );

  const refreshResumes = useCallback(async ({ signal } = {}) => {
    setListLoading(true);
    setListError("");
    try {
      const items = await getResumes({ signal });
      setResumes(items);
      setSelectedResumeId((current) =>
        items.some((item) => item.id === current)
          ? current
          : (items.find((item) => item.is_primary)?.id ?? null),
      );
      return items;
    } catch (error) {
      if (error?.code !== "ERR_CANCELED") {
        setListError(friendlyError(error, "list"));
      }
      return null;
    } finally {
      if (signal && !signal.aborted) setListLoading(false);
      else if (!signal) setListLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!selectedResumeId) {
      setAnalysisHistory([]);
      setAnalysisRecordId(null);
      setHistoryError("");
      setCompareLeftId("");
      setCompareRightId("");
      return undefined;
    }

    const controller = new AbortController();
    setHistoryLoading(true);
    setHistoryError("");
    getResumeAnalyses(selectedResumeId, { signal: controller.signal })
      .then((items) => {
        setAnalysisHistory(items);
        setAnalysisRecordId(items[0]?.id ?? null);
        setCompareLeftId(items[1] ? String(items[1].id) : "");
        setCompareRightId(items[0] ? String(items[0].id) : "");
        if (items[0]) {
          setAnalysis(items[0].analysis);
          setAnalysisResumeId(selectedResumeId);
          setAnalysisFileName(items[0].file_name);
          setAnalysisDate(new Date(items[0].created_at));
        }
      })
      .catch((error) => {
        if (error?.code !== "ERR_CANCELED") {
          setHistoryError(
            "Saved analysis history could not be loaded. Retry to try again.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setHistoryLoading(false);
      });
    return () => controller.abort();
  }, [historyReloadKey, selectedResumeId]);

  useEffect(
    () => () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    },
    [previewUrl],
  );

  useEffect(() => {
    setResumes([]);
    setSelectedResumeId(null);
    setAnalysis(null);
    setAnalysisResumeId(null);
    setAnalysisRecordId(null);
    setAnalysisFileName("");
    setAnalysisDate(null);
    setAnalysisHistory([]);
    setDetails(null);
    setPreviewUrl("");
    const controller = new AbortController();
    void refreshResumes({ signal: controller.signal });
    return () => controller.abort();
  }, [refreshResumes, user?.id]);

  useEffect(() => {
    if (!uploading && !analyzing) return undefined;
    const warnBeforeUnload = (event) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warnBeforeUnload);
    return () => window.removeEventListener("beforeunload", warnBeforeUnload);
  }, [uploading, analyzing]);

  useEffect(
    () => () => {
      uploadControllerRef.current?.abort();
      analysisControllerRef.current?.abort();
    },
    [user?.id],
  );

  function chooseFile(nextFile) {
    setUploadNotice("");
    setUploadError("");
    setUploadProgress(0);
    const validationError = validateFile(nextFile);
    if (validationError) {
      setFile(null);
      setUploadError(validationError);
      return;
    }
    setFile(nextFile);
  }

  function handleFileInput(event) {
    chooseFile(event.target.files?.[0] || null);
    event.target.value = "";
  }

  function openGenericFilePicker() {
    setUploadVersionOfId(null);
    inputRef.current?.click();
  }

  function handleDrop(event) {
    event.preventDefault();
    setIsDragging(false);
    if (!uploading) {
      setUploadVersionOfId(null);
      chooseFile(event.dataTransfer.files?.[0] || null);
    }
  }

  async function handleUpload() {
    if (!file || uploading) return;
    const validationError = validateFile(file);
    if (validationError) {
      setUploadError(validationError);
      return;
    }

    const controller = new AbortController();
    uploadControllerRef.current = controller;
    setUploading(true);
    setUploadProgress(0);
    setUploadError("");
    setUploadNotice("");
    try {
      const uploaded = await uploadResume(file, {
        signal: controller.signal,
        versionOfResumeId: uploadVersionOfId,
        onUploadProgress: (event) => {
          if (event.total) {
            setUploadProgress(
              Math.min(100, Math.round((event.loaded / event.total) * 100)),
            );
          }
        },
      });
      setUploadProgress(100);
      setUploadNotice(
        uploaded.extraction_status === "no_extractable_text"
          ? `${uploaded.file_name} ${uploadVersionOfId ? "version uploaded." : "uploaded."} ${uploaded.extraction_message || "No selectable text was found."}`
          : `${uploaded.file_name} ${uploadVersionOfId ? "version uploaded successfully." : "uploaded successfully."}`,
      );
      setFile(null);
      setUploadVersionOfId(null);
      setAnalysis(null);
      setAnalysisResumeId(null);
      setAnalysisRecordId(null);
      setAnalysisFileName("");
      setAnalysisDate(null);
      setAnalysisHistory([]);
      setCompareLeftId("");
      setCompareRightId("");
      setAnalysisError("");
      setDetails(null);
      const updatedResumes = await refreshResumes();
      const savedResume = updatedResumes?.find(
        (resume) => resume.id === uploaded.id,
      );
      if (savedResume) setSelectedResumeId(savedResume.id);
    } catch (error) {
      if (error?.code === "ERR_CANCELED" || error?.name === "CanceledError") {
        await refreshResumes();
        setUploadNotice(
          "Upload canceled. Refresh the library to verify whether the server completed the upload before cancellation.",
        );
      } else {
        setUploadError(friendlyError(error, "upload"));
      }
    } finally {
      uploadControllerRef.current = null;
      setUploading(false);
    }
  }

  function cancelUpload() {
    uploadControllerRef.current?.abort();
  }

  function selectResume(resume) {
    if (resume.id !== selectedResumeId) {
      setSelectedResumeId(resume.id);
      setAnalysis(null);
      setAnalysisResumeId(null);
      setAnalysisRecordId(null);
      setAnalysisFileName("");
      setAnalysisDate(null);
      setAnalysisHistory([]);
      setCompareLeftId("");
      setCompareRightId("");
      setAnalysisError("");
      setDetails(null);
      setDetailsError("");
    }
  }

  async function handleAnalyze(resumeId = selectedResumeId) {
    if (!resumeId || analyzing || !resumes.some((item) => item.id === resumeId)) {
      return;
    }
    const controller = new AbortController();
    analysisControllerRef.current = controller;
    setSelectedResumeId(resumeId);
    setAnalysis(null);
    setAnalysisResumeId(null);
    setAnalysisRecordId(null);
    setAnalysisFileName("");
    setAnalysisDate(null);
    setAnalysisError("");
    setAnalyzing(true);

    try {
      const result = await analyzeResume(resumeId, {
        signal: controller.signal,
      });
      if (
        result.resume_id !== resumeId ||
        typeof result.analysis?.overall_score !== "number" ||
        typeof result.analysis?.ats_compatibility !== "number"
      ) {
        throw new Error("Unexpected analysis response.");
      }
      setAnalysis(result.analysis);
      setAnalysisResumeId(result.resume_id);
      setAnalysisFileName(
        resumes.find((resume) => resume.id === result.resume_id)?.file_name || "",
      );
      setAnalysisDate(new Date());
      try {
        const history = await getResumeAnalyses(resumeId);
        setAnalysisHistory(history);
        const savedResult = history.find(
          (record) => record.resume_id === resumeId,
        );
        if (savedResult) {
          setAnalysisRecordId(savedResult.id);
          setAnalysisDate(new Date(savedResult.created_at));
          setResumes((current) =>
            current.map((resume) =>
              resume.id === resumeId
                ? {
                    ...resume,
                    latest_analysis: {
                      id: savedResult.id,
                      created_at: savedResult.created_at,
                      overall_score: savedResult.analysis.overall_score,
                      ats_compatibility:
                        savedResult.analysis.ats_compatibility,
                    },
                  }
                : resume,
            ),
          );
        }
      } catch {
        setHistoryError(
          "Analysis succeeded, but saved history could not be refreshed.",
        );
      }
      window.setTimeout(
        () => resultsRef.current?.scrollIntoView({ behavior: "smooth" }),
        0,
      );
    } catch (error) {
      if (error?.code !== "ERR_CANCELED") {
        setAnalysisError(
          error?.message === "Unexpected analysis response."
            ? "The server returned an unexpected analysis response. Please retry."
            : friendlyError(error, "analysis"),
        );
      }
    } finally {
      analysisControllerRef.current = null;
      setAnalyzing(false);
    }
  }

  async function handleViewDetails(resume) {
    if (details?.id === resume.id) {
      setDetails(null);
      setDetailsError("");
      return;
    }
    setDetails(null);
    setDetailsError("");
    setDetailsLoading(true);
    setDetailsLoadingId(resume.id);
    try {
      const response = await getResumeById(resume.id);
      setDetails({
        id: response.id,
        file_name: response.file_name,
        uploaded_at: response.uploaded_at,
        extraction_status: response.extraction_status,
        extraction_message: response.extraction_message,
        extracted_character_count:
          typeof response.extracted_text === "string"
            ? response.extracted_text.length
            : 0,
      });
    } catch (error) {
      setDetailsError(friendlyError(error, "details"));
    } finally {
      setDetailsLoading(false);
      setDetailsLoadingId(null);
    }
  }

  function handleViewAnalysis(record) {
    if (!selectedResume) return;
    setAnalysis(record.analysis);
    setAnalysisResumeId(selectedResume.id);
    setAnalysisRecordId(record.id);
    setAnalysisFileName(record.file_name);
    setAnalysisDate(new Date(record.created_at));
    setAnalysisError("");
    window.setTimeout(
      () => resultsRef.current?.scrollIntoView({ behavior: "smooth" }),
      0,
    );
  }

  async function handleSaveTechnicalSkills(technicalSkills) {
    if (!analysisResumeId || !analysisRecordId) {
      throw new Error("The latest saved resume analysis is unavailable.");
    }
    const response = await updateResumeTechnicalSkills(
      analysisResumeId,
      technicalSkills,
    );
    setAnalysis(response.analysis);
    setAnalysisHistory((current) =>
      current.map((record) =>
        record.id === analysisRecordId
          ? { ...record, analysis: response.analysis }
          : record,
      ),
    );
  }

  async function handleSetPrimary(resume) {
    try {
      await setPrimaryResume(resume.id);
      await refreshResumes();
      setUploadNotice(`${resume.file_name} is now your primary resume.`);
      setUploadError("");
    } catch (error) {
      setUploadError(friendlyError(error, "details"));
    }
  }

  async function handleResumeFile(resume, download) {
    setFileActionResumeId(resume.id);
    setDetailsError("");
    try {
      const blob = await getResumeFile(resume.id, { download });
      const url = URL.createObjectURL(blob);
      if (download) {
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = resume.file_name;
        document.body.append(anchor);
        anchor.click();
        anchor.remove();
        URL.revokeObjectURL(url);
      } else {
        setPreviewFileName(resume.file_name);
        setPreviewUrl(url);
      }
    } catch (error) {
      setDetailsError(friendlyError(error, "details"));
    } finally {
      setFileActionResumeId(null);
    }
  }

  async function handleDelete(resume) {
    if (deletingResumeId !== null) return;
    const confirmed = window.confirm(
      `Delete "${resume.file_name}"? This permanently removes the uploaded resume.`,
    );
    if (!confirmed) return;

    setDeletingResumeId(resume.id);
    try {
      await deleteResume(resume.id);
      setResumes((current) =>
        current.filter((item) => item.id !== resume.id),
      );
      if (selectedResumeId === resume.id) setSelectedResumeId(null);
      await refreshResumes();
      setAnalysis(null);
      setAnalysisResumeId(null);
      setAnalysisRecordId(null);
      setAnalysisFileName("");
      setAnalysisDate(null);
      setAnalysisError("");
      setHistoryReloadKey((value) => value + 1);
      if (details?.id === resume.id) setDetails(null);
      setUploadNotice(`${resume.file_name} was deleted.`);
      setUploadError("");
    } catch (error) {
      setUploadError(friendlyError(error, "delete"));
    } finally {
      setDeletingResumeId(null);
    }
  }

  return (
    <div className="resume-analyzer-page">
      <PageHeader
        eyebrow="Private, AI-powered feedback"
        title="AI Resume Analyzer"
        description="Upload a PDF, choose a resume, and explicitly request a structured AI analysis with actionable feedback."
        action={
          <div className="flex items-center gap-3">
            <span className="rounded-lg border border-white/[0.08] bg-[#11111a] px-3 py-2 text-xs text-slate-400">
              {resumes.length} {resumes.length === 1 ? "resume" : "resumes"}
            </span>
            <button
              className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl bg-violet-500 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-violet-400"
              onClick={openGenericFilePicker}
              type="button"
            >
              <UploadCloud aria-hidden="true" size={15} />
              Upload Resume
            </button>
          </div>
        }
      />

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(300px,0.78fr)_minmax(0,1.22fr)]">
        <div className="space-y-5">
          <section
            aria-labelledby="resume-upload-heading"
            className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-5 sm:p-6"
          >
            <div className="mb-4 flex items-center gap-3">
              <span className="flex size-10 items-center justify-center rounded-xl bg-violet-400/10 text-violet-300">
                <UploadCloud aria-hidden="true" size={18} />
              </span>
              <div>
                <h2
                  className="text-sm font-semibold text-slate-100"
                  id="resume-upload-heading"
                >
                  Add a resume
                </h2>
                <p className="mt-1 text-[11px] text-slate-500">
                  PDF only · Maximum {MAX_FILE_SIZE_LABEL}
                </p>
              </div>
            </div>

            <button
              className={`flex min-h-44 w-full flex-col items-center justify-center rounded-xl border border-dashed px-4 py-5 text-center transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-violet-300 ${
                isDragging
                  ? "border-violet-300 bg-violet-400/[0.08]"
                  : "border-violet-300/25 bg-violet-400/[0.025] hover:border-violet-300/50 hover:bg-violet-400/[0.05]"
              }`}
              disabled={uploading}
              onClick={openGenericFilePicker}
              onDragEnter={(event) => {
                event.preventDefault();
                if (!uploading) setIsDragging(true);
              }}
              onDragLeave={(event) => {
                event.preventDefault();
                setIsDragging(false);
              }}
              onDragOver={(event) => event.preventDefault()}
              onDrop={handleDrop}
              type="button"
            >
              <span className="flex size-11 items-center justify-center rounded-xl bg-violet-400/10 text-violet-300">
                <FileText aria-hidden="true" size={21} />
              </span>
              <span className="mt-3 break-all text-sm font-medium text-slate-200">
                {file?.name || "Drop your PDF here"}
              </span>
              <span className="mt-1 text-[11px] text-slate-500">
                or <span className="text-violet-300">browse files</span>
              </span>
              {file && (
                <span className="mt-2 text-[10px] text-slate-500">
                  {formatBytes(file.size)}
                </span>
              )}
            </button>
            {uploadVersionOfId && (
              <p className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[10px] text-violet-200">
                <span>
                  Uploading a new version of{" "}
                  {resumes.find((resume) => resume.id === uploadVersionOfId)?.file_name}
                </span>
                <button
                  className="underline underline-offset-2"
                  onClick={() => setUploadVersionOfId(null)}
                  type="button"
                >
                  Cancel version upload
                </button>
              </p>
            )}
            <input
              accept=".pdf,application/pdf"
              className="sr-only"
              disabled={uploading}
              onChange={handleFileInput}
              ref={inputRef}
              type="file"
            />

            {uploadError && (
              <div
                className="mt-3 flex items-start gap-2 rounded-lg border border-rose-400/15 bg-rose-400/[0.04] px-3 py-2.5 text-xs text-rose-200"
                role="alert"
              >
                <AlertCircle
                  aria-hidden="true"
                  className="mt-0.5 shrink-0"
                  size={14}
                />
                <span>{uploadError}</span>
              </div>
            )}
            {uploadNotice && (
              <div
                className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-emerald-400/15 bg-emerald-400/[0.04] px-3 py-2.5 text-xs text-emerald-200"
                role="status"
              >
                <div className="flex items-start gap-2">
                  <CheckCircle2
                    aria-hidden="true"
                    className="mt-0.5 shrink-0"
                    size={14}
                  />
                  <span>{uploadNotice}</span>
                </div>
                <Link
                  className="font-semibold underline underline-offset-2 hover:text-white"
                  to="/job-recommendations"
                >
                  View Matched Jobs
                </Link>
              </div>
            )}
            {uploading && (
              <div className="mt-4" role="status">
                <div className="mb-2 flex items-center justify-between text-[11px] text-slate-400">
                  <span>Uploading resume…</span>
                  <span>{uploadProgress}%</span>
                </div>
                <div
                  aria-label="Upload progress"
                  aria-valuemax="100"
                  aria-valuemin="0"
                  aria-valuenow={uploadProgress}
                  className="h-2 overflow-hidden rounded-full bg-white/[0.08]"
                  role="progressbar"
                >
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-violet-500 to-fuchsia-400 transition-all"
                    style={{ width: `${uploadProgress}%` }}
                  />
                </div>
              </div>
            )}
            <div className="mt-4 flex flex-wrap gap-2">
              <button
                className="inline-flex min-h-10 flex-1 items-center justify-center gap-2 rounded-lg bg-violet-500 px-3 py-2 text-xs font-semibold text-white transition hover:bg-violet-400 disabled:cursor-not-allowed disabled:opacity-45"
                disabled={!file || uploading}
                onClick={handleUpload}
                type="button"
              >
                {uploading ? (
                  <LoaderCircle
                    aria-hidden="true"
                    className="animate-spin"
                    size={14}
                  />
                ) : (
                  <UploadCloud aria-hidden="true" size={14} />
                )}
                {uploading
                  ? "Uploading…"
                  : uploadError && file
                    ? "Retry upload"
                    : file
                      ? "Upload PDF"
                      : "Choose PDF"}
              </button>
              {uploading ? (
                <button
                  className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-white/[0.08] px-3 py-2 text-xs text-slate-300 hover:bg-white/[0.04]"
                  onClick={cancelUpload}
                  type="button"
                >
                  <X aria-hidden="true" size={14} />
                  Cancel
                </button>
              ) : (
                <button
                  aria-label="Refresh resume library"
                  className="inline-flex min-h-10 items-center justify-center rounded-lg border border-white/[0.08] px-3 text-slate-400 transition hover:bg-white/[0.04] hover:text-slate-200 disabled:opacity-50"
                  disabled={listLoading}
                  onClick={() => void refreshResumes()}
                  type="button"
                >
                  <RefreshCw
                    aria-hidden="true"
                    className={listLoading ? "animate-spin" : ""}
                    size={14}
                  />
                </button>
              )}
            </div>
            <p className="mt-3 text-[10px] leading-5 text-slate-500">
              The server validates every upload. Resume text is processed by the
              backend and is not saved in browser storage.
            </p>
          </section>

          <section
            aria-labelledby="resume-library-heading"
            className="rounded-2xl border border-white/[0.07] bg-[#11111a] p-5 sm:p-6"
          >
            <div className="mb-4 flex items-center justify-between gap-3">
              <div>
                <h2
                  className="text-sm font-semibold text-slate-100"
                  id="resume-library-heading"
                >
                  Your resume library
                </h2>
                <p className="mt-1 text-[11px] text-slate-500">
                  Manage versions, choose a primary resume, or review analysis history.
                </p>
              </div>
              <button
                aria-label="Refresh resume library"
                className="rounded-lg p-2 text-slate-400 hover:bg-white/[0.04] hover:text-slate-200 disabled:opacity-50"
                disabled={listLoading}
                onClick={() => void refreshResumes()}
                type="button"
              >
                <RefreshCw
                  aria-hidden="true"
                  className={listLoading ? "animate-spin" : ""}
                  size={14}
                />
              </button>
            </div>

            {listLoading ? (
              <LoadingSkeleton />
            ) : listError ? (
              <div
                className="rounded-xl border border-rose-400/15 bg-rose-400/[0.04] p-4"
                role="alert"
              >
                <p className="text-xs text-rose-200">{listError}</p>
                <button
                  className="mt-3 text-xs font-medium text-violet-300 hover:text-violet-200"
                  onClick={() => void refreshResumes()}
                  type="button"
                >
                  Retry loading
                </button>
              </div>
            ) : resumes.length === 0 ? (
              <div className="rounded-xl border border-dashed border-white/10 px-4 py-8 text-center">
                <FileText
                  aria-hidden="true"
                  className="mx-auto text-slate-600"
                  size={25}
                />
                <p className="mt-3 text-xs font-medium text-slate-300">
                  No resumes uploaded yet
                </p>
                <p className="mt-1 text-[11px] text-slate-500">
                  Upload a PDF to create your private resume library.
                </p>
                <button
                  className="mt-4 text-xs font-medium text-violet-300 hover:text-violet-200"
                  onClick={openGenericFilePicker}
                  type="button"
                >
                  Upload your first resume
                </button>
              </div>
            ) : (
              <ul className="space-y-3">
                {resumes.map((resume) => {
                  const selected = resume.id === selectedResumeId;
                  const isLatestVersion = !resumes.some(
                    (item) =>
                      item.version_group_id === resume.version_group_id &&
                      item.version_number > resume.version_number,
                  );
                  return (
                    <li key={resume.id}>
                      <article
                        className={`rounded-xl border p-3.5 transition ${
                          selected
                            ? "border-violet-400/30 bg-violet-400/[0.05] ring-1 ring-violet-400/10"
                            : "border-white/[0.07] bg-white/[0.015] hover:border-white/[0.12]"
                        }`}
                      >
                        <button
                          aria-pressed={selected}
                          className="flex w-full min-w-0 items-start gap-3 text-left"
                          disabled={analyzing || uploading}
                          onClick={() => selectResume(resume)}
                          type="button"
                        >
                          <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-lg bg-violet-400/10 text-violet-300">
                            <FileText aria-hidden="true" size={16} />
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block break-all text-xs font-medium text-slate-200">
                              {resume.file_name}
                            </span>
                            <span className="mt-1 block text-[10px] text-slate-500">
                              Uploaded {formatDate(resume.uploaded_at)}
                            </span>
                            <span className="mt-1 block text-[10px] text-slate-500">
                              Version {resume.version_number}
                              {isLatestVersion ? " · Latest version" : ""}
                              {resume.is_primary ? " · Primary resume" : ""}
                            </span>
                            <span className="mt-1 block text-[10px] text-slate-500">
                              {formatBytes(resume.file_size_bytes)}
                            </span>
                            <span
                              className={`mt-1 block text-[10px] ${
                                resume.latest_analysis
                                  ? "text-emerald-300"
                                  : "text-slate-600"
                              }`}
                            >
                              {resume.latest_analysis
                                ? `Latest analysis: ${resume.latest_analysis.overall_score}/100 · ${formatDate(resume.latest_analysis.created_at)}`
                                : "No saved analysis"}
                            </span>
                          </span>
                          <span
                            aria-hidden="true"
                            className={`mt-1 size-4 shrink-0 rounded-full border ${
                              selected
                                ? "border-violet-300 bg-violet-300 ring-2 ring-violet-300/20"
                                : "border-slate-600"
                            }`}
                          />
                        </button>

                        <div className="mt-3 flex flex-wrap gap-2 border-t border-white/[0.05] pt-3">
                          {!resume.is_primary && (
                            <button
                              className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-amber-300/10 px-2.5 py-1.5 text-[10px] text-amber-200 hover:bg-amber-300/[0.06] disabled:opacity-50"
                              disabled={uploading || deletingResumeId !== null}
                              onClick={() => void handleSetPrimary(resume)}
                              type="button"
                            >
                              <Star aria-hidden="true" size={12} />
                              Set primary
                            </button>
                          )}
                          <button
                            className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-white/[0.07] px-2.5 py-1.5 text-[10px] text-slate-400 hover:bg-white/[0.04] hover:text-slate-200 disabled:opacity-50"
                            disabled={uploading || analyzing}
                            onClick={() => {
                              setUploadVersionOfId(resume.id);
                              setFile(null);
                              setUploadError("");
                              inputRef.current?.click();
                            }}
                            type="button"
                          >
                            <GitBranch aria-hidden="true" size={12} />
                            New version
                          </button>
                          <button
                            className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-white/[0.07] px-2.5 py-1.5 text-[10px] text-slate-400 hover:bg-white/[0.04] hover:text-slate-200 disabled:opacity-50"
                            disabled={fileActionResumeId !== null}
                            onClick={() => void handleResumeFile(resume, false)}
                            type="button"
                          >
                            {fileActionResumeId === resume.id ? (
                              <LoaderCircle
                                aria-hidden="true"
                                className="animate-spin"
                                size={12}
                              />
                            ) : (
                              <Eye aria-hidden="true" size={12} />
                            )}
                            Preview
                          </button>
                          <button
                            className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-white/[0.07] px-2.5 py-1.5 text-[10px] text-slate-400 hover:bg-white/[0.04] hover:text-slate-200 disabled:opacity-50"
                            disabled={fileActionResumeId !== null}
                            onClick={() => void handleResumeFile(resume, true)}
                            type="button"
                          >
                            <Download aria-hidden="true" size={12} />
                            Download
                          </button>
                          <button
                            className="inline-flex min-h-8 items-center gap-1.5 rounded-lg bg-violet-500/15 px-2.5 py-1.5 text-[10px] font-medium text-violet-200 hover:bg-violet-500/25 disabled:opacity-50"
                            disabled={analyzing || deletingResumeId !== null}
                            onClick={() => void handleAnalyze(resume.id)}
                            type="button"
                          >
                            {analyzing && selectedResumeId === resume.id ? (
                              <LoaderCircle
                                aria-hidden="true"
                                className="animate-spin"
                                size={12}
                              />
                            ) : (
                              <Sparkles aria-hidden="true" size={12} />
                            )}
                            Analyze
                          </button>
                          <button
                            className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-white/[0.07] px-2.5 py-1.5 text-[10px] text-slate-400 hover:bg-white/[0.04] hover:text-slate-200 disabled:opacity-50"
                            disabled={detailsLoading}
                            onClick={() => void handleViewDetails(resume)}
                            type="button"
                          >
                            {detailsLoading && detailsLoadingId === resume.id ? (
                              <LoaderCircle
                                aria-hidden="true"
                                className="animate-spin"
                                size={12}
                              />
                            ) : (
                              <Eye aria-hidden="true" size={12} />
                            )}
                            {details?.id === resume.id
                              ? "Hide details"
                              : "View details"}
                          </button>
                          <button
                            className="ml-auto inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-rose-400/10 px-2.5 py-1.5 text-[10px] text-rose-300 hover:bg-rose-400/[0.06] disabled:opacity-50"
                            disabled={
                              deletingResumeId !== null || uploading || analyzing
                            }
                            onClick={() => void handleDelete(resume)}
                            type="button"
                          >
                            {deletingResumeId === resume.id ? (
                              <LoaderCircle
                                aria-hidden="true"
                                className="animate-spin"
                                size={12}
                              />
                            ) : (
                              <Trash2 aria-hidden="true" size={12} />
                            )}
                            Delete
                          </button>
                        </div>
                      </article>
                    </li>
                  );
                })}
              </ul>
            )}

            {detailsError && (
              <p
                className="mt-3 rounded-lg border border-rose-400/15 bg-rose-400/[0.04] px-3 py-2 text-xs text-rose-200"
                role="alert"
              >
                {detailsError}
              </p>
            )}
            {details && (
              <div className="mt-4 rounded-xl border border-white/[0.07] bg-[#0d0d15] p-4">
                <h3 className="text-xs font-semibold text-slate-200">
                  Resume details
                </h3>
                <dl className="mt-3 grid gap-3 text-[11px] sm:grid-cols-2">
                  <div>
                    <dt className="text-slate-500">Filename</dt>
                    <dd className="mt-1 break-all text-slate-300">
                      {details.file_name}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Uploaded</dt>
                    <dd className="mt-1 text-slate-300">
                      {formatDate(details.uploaded_at)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Text extraction</dt>
                    <dd className="mt-1 text-slate-300">
                      {details.extraction_status === "extracted"
                        ? "Selectable text available"
                        : "No selectable text"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Extracted character count</dt>
                    <dd className="mt-1 text-slate-300">
                      {details.extracted_character_count.toLocaleString()}
                    </dd>
                  </div>
                </dl>
                {details.extraction_message && (
                  <p className="mt-3 text-[10px] leading-5 text-slate-500">
                    {details.extraction_message}
                  </p>
                )}
                <p className="mt-3 text-[10px] text-slate-600">
                  Extracted resume text is not displayed here.
                </p>
              </div>
            )}
          </section>
        </div>

        <section
          aria-labelledby="analysis-heading"
          className="min-w-0 rounded-2xl border border-white/[0.07] bg-[#11111a] p-5 sm:p-6"
        >
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
            <div>
              <h2
                className="text-sm font-semibold text-slate-100"
                id="analysis-heading"
              >
                Resume analysis
              </h2>
              <p className="mt-1 text-[11px] text-slate-500">
                Analysis runs only after you explicitly request it.
              </p>
            </div>
            <button
              className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-violet-500 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-violet-400 disabled:cursor-not-allowed disabled:opacity-45"
              disabled={!selectedResume || analyzing || uploading}
              onClick={() => void handleAnalyze()}
              type="button"
            >
              {analyzing ? (
                <LoaderCircle
                  aria-hidden="true"
                  className="animate-spin"
                  size={14}
                />
              ) : (
                <Sparkles aria-hidden="true" size={14} />
              )}
              {analyzing ? "Analyzing…" : "Analyze Resume"}
            </button>
          </div>

          {selectedResume && (
            <div className="mt-4 flex min-w-0 items-center gap-2 rounded-lg border border-white/[0.06] bg-white/[0.02] px-3 py-2.5 text-xs text-slate-300">
              <FileText
                aria-hidden="true"
                className="shrink-0 text-violet-300"
                size={14}
              />
              <span className="min-w-0 break-all">{selectedResume.file_name}</span>
            </div>
          )}

          {selectedResume && (
            <section
              aria-label="Saved analysis history"
              className="mt-4 rounded-xl border border-white/[0.07] bg-[#0d0d15] p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-xs font-semibold text-slate-200">
                    Analysis history
                  </h3>
                  <p className="mt-1 text-[10px] text-slate-500">
                    Includes saved analyses for every version in this resume group.
                  </p>
                </div>
                <button
                  aria-label="Refresh analysis history"
                  className="rounded-md p-2 text-slate-400 hover:bg-white/[0.05] disabled:opacity-50"
                  disabled={historyLoading}
                  onClick={() => setHistoryReloadKey((value) => value + 1)}
                  type="button"
                >
                  <RefreshCw
                    aria-hidden="true"
                    className={historyLoading ? "animate-spin" : ""}
                    size={13}
                  />
                </button>
              </div>
              {historyLoading ? (
                <p className="mt-3 text-[11px] text-slate-500" role="status">
                  Loading saved analyses…
                </p>
              ) : historyError ? (
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                  <p className="text-[11px] text-rose-200" role="alert">
                    {historyError}
                  </p>
                  <button
                    className="text-[11px] text-violet-300 hover:text-violet-200"
                    onClick={() => setHistoryReloadKey((value) => value + 1)}
                    type="button"
                  >
                    Retry
                  </button>
                </div>
              ) : analysisHistory.length === 0 ? (
                <p className="mt-3 text-[11px] text-slate-500">
                  No saved analyses yet. Analyze a resume to keep a dated copy here.
                </p>
              ) : (
                <>
                  <ul className="mt-3 space-y-2">
                    {analysisHistory.map((record) => (
                      <li
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-white/[0.05] px-3 py-2"
                        key={record.id}
                      >
                        <div className="min-w-0">
                          <p className="break-all text-[10px] text-slate-300">
                            {record.file_name} · Version {record.version_number}
                          </p>
                          <p className="mt-1 text-[10px] text-slate-500">
                            {formatDate(record.created_at)} · Overall{" "}
                            {record.analysis.overall_score}/100 · ATS{" "}
                            {record.analysis.ats_compatibility}/100
                          </p>
                        </div>
                        <button
                          className="min-h-8 rounded-md border border-violet-300/15 px-2.5 text-[10px] text-violet-200 hover:bg-violet-300/[0.06]"
                          onClick={() => handleViewAnalysis(record)}
                          type="button"
                        >
                          View analysis
                        </button>
                      </li>
                    ))}
                  </ul>
                  {analysisHistory.length > 1 && (
                    <div className="mt-4 border-t border-white/[0.06] pt-3">
                      <h4 className="text-[11px] font-medium text-slate-300">
                        Compare saved analyses
                      </h4>
                      <div className="mt-2 grid gap-2 sm:grid-cols-2">
                        <label className="min-w-0">
                          <span className="sr-only">Baseline analysis</span>
                          <select
                            className="min-h-9 w-full rounded-md border border-white/[0.08] bg-[#11111a] px-2 text-[10px] text-slate-300"
                            onChange={(event) => setCompareLeftId(event.target.value)}
                            value={compareLeftId}
                          >
                            {analysisHistory.map((record) => (
                              <option key={record.id} value={record.id}>
                                {record.file_name} · {formatDate(record.created_at)}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className="min-w-0">
                          <span className="sr-only">Comparison analysis</span>
                          <select
                            className="min-h-9 w-full rounded-md border border-white/[0.08] bg-[#11111a] px-2 text-[10px] text-slate-300"
                            onChange={(event) => setCompareRightId(event.target.value)}
                            value={compareRightId}
                          >
                            {analysisHistory.map((record) => (
                              <option key={record.id} value={record.id}>
                                {record.file_name} · {formatDate(record.created_at)}
                              </option>
                            ))}
                          </select>
                        </label>
                      </div>
                      {comparedLeft &&
                        comparedRight &&
                        comparedLeft.id !== comparedRight.id && (
                          <div className="mt-3 grid gap-3 sm:grid-cols-2">
                            {[
                              ["Overall score", "overall_score"],
                              ["ATS compatibility", "ats_compatibility"],
                            ].map(([label, key]) => {
                              const difference =
                                comparedRight.analysis[key] -
                                comparedLeft.analysis[key];
                              return (
                                <p
                                  className="rounded-lg bg-white/[0.025] px-3 py-2 text-[10px] text-slate-400"
                                  key={key}
                                >
                                  {label}: {difference > 0 ? "+" : ""}
                                  {difference} points
                                </p>
                              );
                            })}
                            <div className="sm:col-span-2">
                              <p className="text-[10px] text-slate-400">
                                New technical skills in the comparison analysis:
                              </p>
                              <p className="mt-1 break-words text-[10px] text-slate-300">
                                {comparedRight.analysis.technical_skills
                                  .filter(
                                    (skill) =>
                                      !comparedLeft.analysis.technical_skills.some(
                                        (previous) =>
                                          previous.toLowerCase() ===
                                          skill.toLowerCase(),
                                      ),
                                  )
                                  .join(", ") || "No new skills identified."}
                              </p>
                            </div>
                            <div className="sm:col-span-2">
                              <p className="text-[10px] text-slate-400">
                                Technical skills no longer listed:
                              </p>
                              <p className="mt-1 break-words text-[10px] text-slate-300">
                                {comparedLeft.analysis.technical_skills
                                  .filter(
                                    (skill) =>
                                      !comparedRight.analysis.technical_skills.some(
                                        (current) =>
                                          current.toLowerCase() ===
                                          skill.toLowerCase(),
                                      ),
                                  )
                                  .join(", ") || "No skills removed."}
                              </p>
                            </div>
                          </div>
                        )}
                    </div>
                  )}
                </>
              )}
            </section>
          )}

          {analyzing && (
            <div
              className="mt-5 flex items-center gap-3 rounded-xl border border-violet-400/15 bg-violet-400/[0.04] p-4 text-xs text-violet-100"
              role="status"
            >
              <LoaderCircle
                aria-hidden="true"
                className="shrink-0 animate-spin text-violet-300"
                size={18}
              />
              <span>Analyzing your resume with AI. This may take a little while…</span>
            </div>
          )}

          {analysisError && (
            <div
              className="mt-4 flex flex-col gap-3 rounded-xl border border-rose-400/15 bg-rose-400/[0.04] p-4 sm:flex-row sm:items-center sm:justify-between"
              role="alert"
            >
              <p className="text-xs leading-5 text-rose-200">{analysisError}</p>
              {selectedResume && (
                <button
                  className="inline-flex shrink-0 items-center gap-1.5 text-xs font-medium text-violet-300 hover:text-violet-200"
                  disabled={analyzing}
                  onClick={() => void handleAnalyze()}
                  type="button"
                >
                  <RefreshCw aria-hidden="true" size={13} />
                  Retry analysis
                </button>
              )}
            </div>
          )}

          {!analysis && !analyzing && !analysisError && (
            <div className="mt-5 rounded-xl border border-dashed border-white/10 px-4 py-10 text-center">
              <span className="mx-auto flex size-11 items-center justify-center rounded-xl bg-violet-400/10 text-violet-300">
                <Sparkles aria-hidden="true" size={19} />
              </span>
              <p className="mt-3 text-xs font-medium text-slate-300">
                {selectedResume
                  ? "Ready when you are"
                  : "Select a resume to begin"}
              </p>
              <p className="mx-auto mt-1 max-w-sm text-[11px] leading-5 text-slate-500">
                {selectedResume
                  ? "Your resume will only be analyzed after you press Analyze Resume."
                  : "Choose a resume from your library. New uploads are not analyzed automatically."}
              </p>
            </div>
          )}
        </section>
      </div>

      {blocker.state === "blocked" && (
        <div
          aria-labelledby="resume-navigation-warning"
          aria-modal="true"
          className="no-print fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
          role="alertdialog"
        >
          <div className="w-full max-w-md rounded-2xl border border-white/10 bg-[#151520] p-5 shadow-2xl">
            <h2
              className="text-sm font-semibold text-white"
              id="resume-navigation-warning"
            >
              {uploading ? "Upload in progress" : "Analysis in progress"}
            </h2>
            <p className="mt-2 text-xs leading-5 text-slate-400">
              Leaving now will cancel the current request. Continue only if
              you’re ready to stop it.
            </p>
            <div className="mt-5 flex justify-end gap-2">
              <button
                className="min-h-9 rounded-lg border border-white/[0.08] px-3 text-xs text-slate-300 hover:bg-white/[0.04]"
                onClick={() => blocker.reset()}
                type="button"
              >
                Stay here
              </button>
              <button
                className="min-h-9 rounded-lg bg-rose-500/90 px-3 text-xs font-medium text-white hover:bg-rose-500"
                onClick={() => blocker.proceed()}
                type="button"
              >
                Leave page
              </button>
            </div>
          </div>
        </div>
      )}

      {analysis &&
        selectedResume &&
        analysisDate &&
        analysisResumeId === selectedResume.id && (
        <ResumeAnalysisResults
          analysis={analysis}
          analysisDate={analysisDate}
          canEditTechnicalSkills={
            Boolean(analysisRecordId) &&
            analysisRecordId === analysisHistory[0]?.id &&
            analysisHistory[0]?.resume_id === selectedResume.id
          }
          onSaveTechnicalSkills={handleSaveTechnicalSkills}
          reportRef={resultsRef}
          resumeFileName={analysisFileName || selectedResume.file_name}
        />
      )}
      {previewUrl && (
        <div
          aria-labelledby="resume-preview-title"
          aria-modal="true"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-3 sm:p-6"
          role="dialog"
        >
          <div className="flex h-[min(90vh,900px)] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-white/10 bg-[#11111a]">
            <div className="flex items-center justify-between gap-3 border-b border-white/[0.07] px-4 py-3">
              <h2
                className="min-w-0 break-all text-xs font-medium text-slate-200"
                id="resume-preview-title"
              >
                Preview: {previewFileName}
              </h2>
              <button
                aria-label="Close resume preview"
                className="shrink-0 rounded-lg p-2 text-slate-400 hover:bg-white/[0.05] hover:text-white"
                onClick={() => setPreviewUrl("")}
                type="button"
              >
                <X aria-hidden="true" size={16} />
              </button>
            </div>
            <iframe
              className="min-h-0 flex-1 bg-white"
              src={previewUrl}
              title={`PDF preview of ${previewFileName}`}
            />
          </div>
        </div>
      )}
    </div>
  );
}
