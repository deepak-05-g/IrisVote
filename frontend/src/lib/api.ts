import { API_BASE_URL } from "./config";

export type RegistrationPayload = {
  synthetic_voter_id: string;
};

export type RegistrationResponse = RegistrationPayload & {
  id: number;
  status: string;
  created_at: string;
};

export type RegistrationSummary = {
  id: number;
  synthetic_voter_id: string;
};

export type IrisEnrollment = {
  id: number;
  registration_id: number;
  eye_side: "left" | "right";
  source: "manual" | "research_dataset";
  status: "PROCESSING" | "PROCESSED" | "FAILED";
  quality: {
    sharpness: number;
    contrast: number;
    valid_iris_fraction: number;
    iris_area_fraction: number;
  } | null;
  algorithm_version: string;
  template_format_version: number;
  failure_code: string | null;
  created_at: string;
};

export const REVIEW_STATUS_OPTIONS = [
  { value: "PENDING_REVIEW", label: "Pending review" },
  { value: "UNDER_REVIEW", label: "Under review" },
  { value: "CONFIRMED_POTENTIAL_DUPLICATE", label: "Confirm potential duplicate for follow-up" },
  { value: "DISMISSED", label: "Dismiss alert" },
  { value: "ESCALATED", label: "Escalate alert" },
] as const;

export type ReviewStatus = (typeof REVIEW_STATUS_OPTIONS)[number]["value"];

export const REVIEW_STATUS_TRANSITIONS: Record<ReviewStatus, readonly ReviewStatus[]> = {
  PENDING_REVIEW: ["UNDER_REVIEW", "DISMISSED", "ESCALATED"],
  UNDER_REVIEW: ["CONFIRMED_POTENTIAL_DUPLICATE", "DISMISSED", "ESCALATED"],
  ESCALATED: ["UNDER_REVIEW", "CONFIRMED_POTENTIAL_DUPLICATE", "DISMISSED"],
  CONFIRMED_POTENTIAL_DUPLICATE: [],
  DISMISSED: [],
};

export type AlertSort = "newest" | "lowest_distance";
export type OfficerRole = "ADMIN" | "REVIEWER" | "VIEWER";

export type Officer = {
  revision: number;
  id: string;
  full_name: string;
  username: string;
  role: OfficerRole;
  is_active: boolean;
  created_at: string;
  updated_at: string;
};

export type OfficerLoginResponse = {
  access_token: string;
  token_type: "bearer";
  expires_at: string;
  officer: Officer;
};

export type OfficerAuditEvent = {
  id: number;
  actor_officer_id: string | null;
  target_officer_id: string;
  action: "BOOTSTRAP_ADMIN_CREATED" | "OFFICER_CREATED" | "ROLE_CHANGED" | "ACTIVATED" | "DEACTIVATED";
  previous_role: OfficerRole | null;
  new_role: OfficerRole | null;
  previous_is_active: boolean | null;
  new_is_active: boolean | null;
  created_at: string;
};

export type BiometricDeletionEvent = {
  id: number;
  action: "ENROLLMENT_BIOMETRIC_DATA_DELETED";
  enrollment_reference: number;
  registration_reference: number;
  officer_id: string;
  officer_name: string;
  affected_alert_count: number;
  preserved_review_count: number;
  created_at: string;
};

export type BiometricDeletionEventDetail = BiometricDeletionEvent & {
  affected_alerts: Array<{
    alert_reference: number;
    candidate_registration_reference: number;
    status: string;
    review_note: string | null;
    reviewed_by: string | null;
    reviewed_at: string | null;
    alert_created_at: string;
  }>;
  preserved_reviews: Array<{
    alert_reference: number;
    review_reference: number;
    previous_status: string;
    new_status: string;
    note: string;
    reviewer_id: string;
    created_at: string;
  }>;
};

export type MatchingStatus =
  | "ENROLLED"
  | "MATCHING"
  | "MATCHED_REVIEW_REQUIRED"
  | "NO_POTENTIAL_MATCH"
  | "MATCHING_FAILED";

export type RegistrationRecord = {
  id: number;
  synthetic_voter_id: string;
  full_name: string;
  status: string;
  created_at: string;
};

export type IrisEnrollmentRecord = {
  id: number;
  eye_side: "left" | "right";
  processing_status: string;
  matching_status: MatchingStatus;
  algorithm_version: string;
  template_format_version: number;
  created_at: string;
};

export type OfficerDashboardSummary = {
  total_registrations: number;
  total_iris_enrollments: number;
  total_duplicate_alerts: number;
  pending_review_alerts: number;
  under_review_alerts: number;
  dismissed_alerts: number;
  escalated_alerts: number;
  confirmed_potential_duplicate_alerts: number;
};

export type DuplicateAlert = {
  revision: number;
  superseded_at: string | null;
  id: number;
  enrollment_id: number;
  candidate_registration_id: number;
  candidate_enrollment_id: number;
  query_registration: RegistrationRecord;
  candidate_registration: RegistrationRecord;
  score: number;
  threshold: number;
  valid_bits: number;
  angular_shift: number;
  eye_side: "left" | "right";
  status: ReviewStatus;
  algorithm_version: string;
  template_format_version: number;
  review_note: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
};

export type DuplicateAlertDetail = DuplicateAlert & {
  query_enrollment: IrisEnrollmentRecord;
  candidate_enrollment: IrisEnrollmentRecord;
  review_history: Array<{
    id: number;
    previous_status: string;
    new_status: ReviewStatus;
    decision: ReviewStatus;
    note: string;
    reviewer_id: string;
    reviewer_name: string | null;
    created_at: string;
  }>;
};

export type RankedCandidate = {
  candidate_registration_id: number;
  candidate_enrollment_id: number;
  candidate_voter_id: string;
  candidate_name: string;
  registration_status: string;
  score: number;
  threshold: number;
  valid_bits: number;
  angular_shift: number;
  eye_side: "left" | "right";
  potential_match: boolean;
  algorithm_version: string;
  template_format_version: number;
};

export class IrisEnrollmentError extends Error {
  enrollment?: IrisEnrollment;
  status?: number;

  constructor(message: string) {
    super(message);
    this.name = "IrisEnrollmentError";
  }
}

async function apiFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(input, init);
  } catch {
    init?.signal?.throwIfAborted();
    throw new IrisEnrollmentError(
      "IrisVote API is unavailable. Check your connection and try again.",
    );
  }
}

async function parseApiResponse<T>(response: Response): Promise<T> {
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body?.detail;
    const saved = detail?.enrollment;
    const enrollment = Number.isSafeInteger(saved?.id) && Number.isSafeInteger(saved?.registration_id)
      && (saved.status === "PROCESSED" || saved.status === "FAILED") ? saved as IrisEnrollment : undefined;
    const messages: Record<number, string> = {
      400: "The request could not be read. Check the form and try again.",
      401: "Sign-in failed or your officer session expired.",
      403: "Your officer account cannot perform this action.",
      404: "This record is no longer available.",
      408: "The request took too long. Check your connection and try again.",
      409: "The record changed or already exists. Refresh the current information.",
      413: "The upload exceeds the allowed size.",
      415: "Choose a PNG or JPEG image.",
      422: "Check the submitted fields and image format, then try again.",
      429: "Too many requests. Wait briefly before trying again.",
    };
    let message = messages[response.status] ?? "The server could not complete the request. Try again shortly.";
    if (response.status === 409 && detail === "Synthetic voter ID is already registered") message = detail;
    if (enrollment?.status === "PROCESSED") message = "Enrollment was saved; matching could not complete.";
    if (enrollment?.status === "FAILED") message = "The image could not be processed. See the saved attempt below.";
    const error = new IrisEnrollmentError(message);
    error.status = response.status;
    error.enrollment = enrollment;
    throw error;
  }
  if (body === null || typeof body !== "object") {
    const error = new IrisEnrollmentError("IrisVote API returned an invalid response.");
    error.status = response.status;
    throw error;
  }
  return body as T;
}

export type PageOptions = { before?: number; limit?: number; signal?: AbortSignal; search?: string; eye?: string; currentOnly?: boolean };

function pageQuery(options: PageOptions) {
  const query = new URLSearchParams();
  if (options.before !== undefined) query.set("before_id", String(options.before));
  if (options.limit !== undefined) query.set("limit", String(options.limit));
  if (options.search) query.set("search", options.search);
  return query;
}

async function authenticatedRequest<T>(
  path: string,
  token: string,
  init?: RequestInit,
): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("Authorization", `Bearer ${token}`);
  const response = await apiFetch(`${API_BASE_URL}${path}`, {
    cache: "no-store",
    ...init,
    headers,
  });
  return parseApiResponse<T>(response);
}

export async function loginOfficer(
  username: string,
  password: string,
  signal?: AbortSignal,
): Promise<OfficerLoginResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
    signal,
  });
  return parseApiResponse<OfficerLoginResponse>(response);
}

export async function getCurrentOfficer(token: string): Promise<Officer> {
  return authenticatedRequest<Officer>("/api/v1/auth/me", token);
}

export async function logoutOfficer(token: string): Promise<void> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/auth/logout`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    signal: AbortSignal.timeout(10000),
  });
  if (!response.ok) await parseApiResponse<void>(response);
}

export async function listOfficers(token: string, signal?: AbortSignal): Promise<Officer[]> {
  return authenticatedRequest<Officer[]>("/api/v1/officers", token, { signal });
}

export async function listOfficerAuditEvents(token: string, options: PageOptions = {}): Promise<OfficerAuditEvent[]> {
  return authenticatedList(`/api/v1/officers/audit-events?${pageQuery(options)}`, token, options.signal);
}

export async function createOfficer(
  token: string,
  payload: {
    full_name: string;
    username: string;
    password: string;
    role: OfficerRole;
  },
  signal?: AbortSignal,
): Promise<Officer> {
  return authenticatedRequest<Officer>("/api/v1/officers", token, {
    signal,
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function updateOfficer(
  token: string,
  officerId: string,
  payload: { role?: OfficerRole; is_active?: boolean; expected_revision: number },
  signal?: AbortSignal,
): Promise<Officer> {
  return authenticatedRequest<Officer>(`/api/v1/officers/${encodeURIComponent(officerId)}`, token, {
    method: "PATCH",
    signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function deleteIrisEnrollmentBiometricData(
  token: string,
  enrollmentId: number,
  confirmation: string,
  signal?: AbortSignal,
): Promise<BiometricDeletionEvent> {
  return authenticatedRequest(
    `/api/v1/iris-enrollments/${enrollmentId}/biometric-data`,
    token,
    {
      method: "DELETE",
      signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirmation }),
    },
  );
}

export async function listBiometricDeletionEvents(token: string, options: PageOptions = {}): Promise<BiometricDeletionEvent[]> {
  return authenticatedList(`/api/v1/biometric-deletion-events?${pageQuery(options)}`, token, options.signal);
}

export async function getBiometricDeletionEvent(
  token: string,
  eventId: number,
  signal?: AbortSignal,
): Promise<BiometricDeletionEventDetail> {
  return authenticatedRequest(`/api/v1/biometric-deletion-events/${eventId}`, token, { signal });
}

export async function listDuplicateAlerts(
  token: string, status?: ReviewStatus, sortBy: AlertSort = "newest", options: PageOptions = {},
): Promise<DuplicateAlert[]> {
  const query = pageQuery(options);
  query.set("sort_by", sortBy);
  if (options.eye) query.set("eye", options.eye);
  if (options.currentOnly) query.set("current_only", "true");
  if (status) query.set("status", status);
  return authenticatedList(`/api/v1/duplicate-alerts?${query}`, token, options.signal);
}

export async function getOfficerDashboardSummary(token: string, signal?: AbortSignal): Promise<OfficerDashboardSummary> {
  return authenticatedRequest<OfficerDashboardSummary>("/api/v1/officer-dashboard/summary", token, { signal });
}

export const REVIEW_HISTORY_PAGE_SIZE = 20;

export async function getDuplicateAlert(token: string, alertId: number, signal?: AbortSignal, historyBefore?: number): Promise<DuplicateAlertDetail> {
  const query = new URLSearchParams({ history_limit: String(REVIEW_HISTORY_PAGE_SIZE + 1) });
  if (historyBefore !== undefined) query.set("history_before_id", String(historyBefore));
  return authenticatedRequest<DuplicateAlertDetail>(`/api/v1/duplicate-alerts/${alertId}?${query}`, token, { signal });
}

export async function reloadConflictingAlert(token: string, alertId: number, signal?: AbortSignal): Promise<DuplicateAlertDetail | null> {
  try {
    return await getDuplicateAlert(token, alertId, signal);
  } catch (error) {
    if (error instanceof IrisEnrollmentError && error.status === 404) return null;
    throw error;
  }
}

export async function updateDuplicateAlert(
  token: string,
  alertId: number,
  status: ReviewStatus,
  note: string,
  expectedStatus: ReviewStatus,
  expectedRevision: number,
  signal?: AbortSignal,
): Promise<DuplicateAlertDetail> {
  return authenticatedRequest<DuplicateAlertDetail>(
    `/api/v1/duplicate-alerts/${alertId}/review?history_limit=${REVIEW_HISTORY_PAGE_SIZE + 1}`,
    token,
    {
      method: "PATCH",
      signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status, note, expected_status: expectedStatus, expected_revision: expectedRevision }),
    },
  );
}

type MatchingResult = {
  matching_status: MatchingStatus;
  matching_failure_code: string | null;
  comparison_count: number;
  potential_match_count: number;
};

export async function getIrisMatchingStatus(token: string, enrollmentId: number, signal?: AbortSignal): Promise<MatchingResult> {
  return authenticatedRequest(`/api/v1/iris-enrollments/${enrollmentId}/matching-status`, token, { signal });
}

export async function runIrisMatching(token: string, enrollmentId: number, signal?: AbortSignal): Promise<MatchingResult & {
  ranked_candidates: RankedCandidate[];
}> {
  return authenticatedRequest(`/api/v1/iris-enrollments/${enrollmentId}/match`, token, { method: "POST", signal });
}

async function authenticatedList<T>(path: string, token: string, signal?: AbortSignal): Promise<T[]> {
  const data = await authenticatedRequest<T[]>(path, token, { signal });
  if (!Array.isArray(data)) throw new IrisEnrollmentError("IrisVote API returned an invalid response.");
  return data;
}

export async function listRegistrations(token: string, options: PageOptions = {}): Promise<RegistrationSummary[]> {
  return authenticatedList(`/api/v1/registrations?${pageQuery(options)}`, token, options.signal);
}

export async function listIrisEnrollments(token: string, registrationId: number, options: PageOptions = {}): Promise<IrisEnrollment[]> {
  return authenticatedList(`/api/v1/registrations/${registrationId}/iris-enrollments?${pageQuery(options)}`, token, options.signal);
}

export async function getResearchImportSettings(token: string, signal?: AbortSignal): Promise<{ dataset_name: string | null }> {
  return authenticatedRequest("/api/v1/research-datasets/import-settings", token, { signal });
}

export async function submitIrisImage(
  token: string,
  registrationId: number,
  eyeSide: "left" | "right",
  file: File,
  source: "manual" | "research_dataset",
  datasetName?: string,
  subjectReference?: string,
  signal?: AbortSignal,
): Promise<IrisEnrollment> {
  const form = new FormData();
  form.set("eye_side", eyeSide);
  form.set("file", file, file.type === "image/jpeg" ? "iris.jpg" : "iris.png");
  const endpoint = source === "manual"
    ? `/api/v1/registrations/${registrationId}/iris-enrollments`
    : "/api/v1/research-datasets/import";
  if (source === "research_dataset") {
    form.set("registration_id", String(registrationId));
    form.set("dataset_name", datasetName || "");
    form.set("subject_reference", subjectReference || "");
  }
  return authenticatedRequest(endpoint, token, { method: "POST", body: form, signal });
}

export async function createRegistration(
  token: string,
  payload: RegistrationPayload,
  signal?: AbortSignal,
): Promise<RegistrationResponse> {
  return authenticatedRequest("/api/v1/registrations", token, {
    signal,
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export type Sample = "A" | "B" | "poor";
export type Trace = { sample: Sample; frames: string[] };
export function getSample(token: string, sample: Sample, signal?: AbortSignal) {
  return authenticatedRequest<Trace>(`/api/v1/synthetic-samples/${sample}`, token, { signal });
}

export type Overview = {
  counts: OfficerDashboardSummary & { resolved: number };
  processing: Record<string, number>;
  matching: Record<string, number>;
  failures: Record<string, number>;
  comparisons: number;
  trend: { date: string; count: number }[];
  recent: (RegistrationSummary & { created_at: string })[];
  alerts: Pick<DuplicateAlert, "id" | "enrollment_id" | "status" | "created_at" | "eye_side" | "score" | "candidate_registration_id">[];
  algorithm: string;
  format: number;
  threshold: number;
  gallery_limit: number;
  database: string;
  disposable: boolean;
};
export function getOverview(token: string, signal: AbortSignal) {
  return authenticatedRequest<Overview>("/api/v1/workspace/overview", token, { signal });
}

export type ReviewEvent = {
  id: number; alert_id: number; reviewer: string | null; created_at: string;
  previous_status: ReviewStatus; new_status: ReviewStatus; note: string;
};
export function getReviews(token: string, options: PageOptions) {
  return authenticatedList<ReviewEvent>(`/api/v1/workspace/reviews?${pageQuery(options)}`, token, options.signal);
}

export async function readiness(signal: AbortSignal) {
  const response = await apiFetch(`${API_BASE_URL}/health/ready`, { signal, cache: "no-store" });
  return (await parseApiResponse<{ status: string }>(response)).status === "ready";
}
