import type {
  ApiErrorBody,
  Application,
  ApplicationDeleteResponse,
  ApplicationList,
  ApplicationUpdate,
  AppliedResponse,
  ApproveResponse,
  Dashboard,
  DraftResponse,
  Health,
  InterviewAnswerResponse,
  InterviewDetailResponse,
  InterviewListResponse,
  InterviewStart,
  JobSearchResponse,
  LlmStatus,
  ResumeInfo,
  ResumeUpload,
  ReminderList,
  Trace,
} from "./types";
import { getAccessToken } from "../lib/auth";

const API_BASE = (
  import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000/api"
).replace(/\/$/, "");
const SESSION_KEY = "placement_copilot_session_id";
const SESSION_HEADER = "X-Session-Id";
const REQUEST_TIMEOUT_MS = 180_000;
const WAKING_CODES = new Set([502, 503, 504]);

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId?: string;
  readonly details?: unknown;
  readonly retryable: boolean;

  constructor(
    message: string,
    status = 0,
    code = "unknown_error",
    requestId?: string,
    details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
    this.retryable =
      code === "network_error" ||
      code === "server_waking" ||
      WAKING_CODES.has(status);
  }
}

function createId(): string {
  if (
    typeof crypto !== "undefined" &&
    typeof crypto.randomUUID === "function"
  ) {
    return crypto.randomUUID();
  }
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (char) => {
    const random = (Math.random() * 16) | 0;
    const value = char === "x" ? random : (random & 0x3) | 0x8;
    return value.toString(16);
  });
}

export function getSessionId(): string {
  const existing = localStorage.getItem(SESSION_KEY);
  if (existing) {
    return existing;
  }
  const generated = createId();
  localStorage.setItem(SESSION_KEY, generated);
  return generated;
}

export function clearSessionId(): void {
  localStorage.removeItem(SESSION_KEY);
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });
}

async function readJson(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) {
    return null;
  }
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

async function doRequest<T>(path: string, init: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timeout = window.setTimeout(
    () => controller.abort(),
    REQUEST_TIMEOUT_MS,
  );
  const headers = new Headers(init.headers);
  headers.set(SESSION_HEADER, getSessionId());
  headers.set("Accept", "application/json");
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  // Signed in: the bearer token decides which workspace the server uses, and
  // the X-Session-Id header above lets it adopt anonymous progress on first
  // sign-in. Signed out: the header alone identifies the browser session.
  const token = await getAccessToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  try {
    const response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers,
      credentials: "include",
      signal: controller.signal,
    });

    const sessionId = response.headers.get(SESSION_HEADER);
    if (sessionId) {
      localStorage.setItem(SESSION_KEY, sessionId);
    }

    const payload = await readJson(response);
    const waking = WAKING_CODES.has(response.status);
    if (!response.ok) {
      const body = (payload ?? {}) as ApiErrorBody;
      const message = waking
        ? "The workspace is waking up. Wait a moment and try again."
        : (body.error?.message ??
          body.detail ??
          `Request failed with status ${response.status}.`);
      throw new ApiError(
        message,
        response.status,
        waking ? "server_waking" : (body.error?.code ?? "http_error"),
        body.request_id,
        body.error?.details,
      );
    }

    if (payload === null) {
      throw new ApiError(
        "The workspace is still starting. Wait a moment and try again.",
        503,
        "server_waking",
      );
    }

    return payload as T;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiError(
        "The request timed out. The workspace may still be waking; wait a moment and try again.",
        0,
        "timeout",
      );
    }
    throw new ApiError(
      "Cannot reach the API. The workspace may be waking up; try again in a moment.",
      0,
      "network_error",
    );
  } finally {
    window.clearTimeout(timeout);
  }
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  retries = 1,
): Promise<T> {  let lastError: unknown;
  for (let attempt = 0; attempt <= retries; attempt += 1) {
    try {
      return await doRequest<T>(path, init);
    } catch (error) {
      lastError = error;
      const canRetry =
        error instanceof ApiError && error.retryable && attempt < retries;
      if (!canRetry) {
        throw error;
      }
      const slowRecovery =
        error instanceof ApiError &&
        (error.code === "server_waking" || error.status >= 500);
      await delay((slowRecovery ? 1_000 : 250) * (attempt + 1));
    }
  }
  throw lastError;
}

/**
 * Fetch a calendar file and hand it to the browser as a download.
 *
 * Deliberately separate from `request()`: that helper parses every body as
 * JSON and treats an unparseable payload as "server waking", which would break
 * a `text/calendar` response. The filename comes from Content-Disposition,
 * which the backend exposes through CORS.
 */
export async function downloadDeadlineIcs(
  applicationId: number,
  fallbackName = "placemark-deadline.ics",
): Promise<void> {
  const headers = new Headers({ Accept: "text/calendar" });
  headers.set(SESSION_HEADER, getSessionId());
  const token = await getAccessToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE}/applications/${applicationId}/deadline.ics`, {
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let message = `Could not build the calendar file (${response.status}).`;
    try {
      const body = (await response.json()) as ApiErrorBody;
      message = body.error?.message ?? body.detail ?? message;
    } catch {
      // Non-JSON error body; keep the generic message.
    }
    throw new ApiError(message, response.status, "calendar_export_failed");
  }

  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
  const filename = match?.[1]?.trim() || fallbackName;

  const url = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.rel = "noopener";
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    URL.revokeObjectURL(url);
  }
}

/**
 * Download the approved cover note and resume draft as one text file.
 *
 * Kept separate from `request()` for the same reason as the calendar export:
 * the body is `text/plain`, not JSON.
 */
export async function downloadApplicationExport(
  applicationId: number,
  fallbackName = "placemark-application.txt",
): Promise<void> {
  const headers = new Headers({ Accept: "text/plain" });
  headers.set(SESSION_HEADER, getSessionId());
  const token = await getAccessToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE}/applications/${applicationId}/export`, {
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let message = `Could not export the drafts (${response.status}).`;
    try {
      const body = (await response.json()) as ApiErrorBody;
      message = body.error?.message ?? body.detail ?? message;
    } catch {
      // Non-JSON error body; keep the generic message.
    }
    throw new ApiError(message, response.status, "draft_export_failed");
  }

  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
  const filename = match?.[1]?.trim() || fallbackName;

  const url = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.rel = "noopener";
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    URL.revokeObjectURL(url);
  }
}

export const api = {
  getHealth: () => request<Health>("/health", {}, 1),
  deleteSession: () =>
    request<{ deleted: number }>("/session", { method: "DELETE" }, 0),
  getAuthConfig: () =>
    request<{ enabled: boolean; user: { id: string; email: string } | null }>(
      "/auth/config",
      {},
      0,
    ),
  deleteAccount: () =>
    request<{ deleted: number }>("/auth/account", { method: "DELETE" }, 0),
  getLatestResume: () => request<ResumeInfo>("/resume/latest"),
  uploadResume: (file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<ResumeUpload>("/resume/upload", { method: "POST", body }, 0);
  },
  deleteResume: () =>
    request<{ deleted: number }>("/resume/current", { method: "DELETE" }, 0),
  searchJobs: (query: string, location?: string, sort?: string) =>
    request<JobSearchResponse>(
      "/jobs/search",
      { method: "POST", body: JSON.stringify({ query, location, sort }) },
      0,
    ),
  draftApplication: (jobId: number) =>
    request<DraftResponse>(
      "/applications/draft",
      { method: "POST", body: JSON.stringify({ job_id: jobId }) },
      0,
    ),
  getApplications: () => request<ApplicationList>("/applications"),
  updateApplication: (applicationId: number, draft: ApplicationUpdate) =>
    request<Application>(
      `/applications/${applicationId}`,
      { method: "PATCH", body: JSON.stringify(draft) },
      0,
    ),
  approveApplication: (applicationId: number) =>
    request<ApproveResponse>(
      `/applications/${applicationId}/approve`,
      { method: "POST" },
      0,
    ),
  markApplicationApplied: (applicationId: number) =>
    request<AppliedResponse>(
      `/applications/${applicationId}/applied`,
      { method: "POST" },
      0,
    ),
  deleteApplication: (applicationId: number) =>
    request<ApplicationDeleteResponse>(
      `/applications/${applicationId}`,
      { method: "DELETE" },
      0,
    ),
  startInterview: (goal: string) =>
    request<InterviewStart>(
      "/interviews",
      { method: "POST", body: JSON.stringify({ goal }) },
      0,
    ),
  submitInterviewAnswer: (interviewId: number, answer: string) =>
    request<InterviewAnswerResponse>(
      `/interviews/${interviewId}/evaluate`,
      {
        method: "POST",
        body: JSON.stringify({ interview_id: interviewId, answer }),
      },
      0,
    ),
  getInterview: (interviewId: number) =>
    request<InterviewDetailResponse>(`/interviews/${interviewId}`, {}, 0),
  listInterviews: () => request<InterviewListResponse>("/interviews", {}, 0),
  getDashboard: () => request<Dashboard>("/dashboard"),
  getReminders: () => request<ReminderList>("/reminders", {}, 0),
  getTraces: () => request<Trace[]>("/traces"),
  getLlmStatus: () => request<LlmStatus>("/llm/status", {}, 0),
};
