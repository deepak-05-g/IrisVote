const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

export type RegistrationPayload = {
  synthetic_voter_id: string;
  full_name: string;
  date_of_birth: string;
  address: string;
  contact_number?: string;
};

export type RegistrationResponse = RegistrationPayload & {
  id: number;
  status: string;
  created_at: string;
};

export type RegistrationSummary = {
  id: number;
  synthetic_voter_id: string;
  full_name: string;
};

export type IrisEnrollment = {
  id: number;
  registration_id: number;
  eye_side: "left" | "right";
  source: "manual" | "research_dataset";
  dataset_name: string | null;
  status: "PROCESSING" | "PROCESSED" | "FAILED";
  quality: {
    sharpness: number;
    contrast: number;
    valid_iris_fraction: number;
    iris_area_fraction: number;
  } | null;
  algorithm_version: string;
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
};

export class IrisEnrollmentError extends Error {
  enrollment?: IrisEnrollment;
}

async function parseApiResponse<T>(response: Response): Promise<T> {
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body?.detail;
    const message = typeof detail === "string" ? detail : detail?.message;
    const error = new IrisEnrollmentError(message || "The request could not be completed.");
    if (detail?.enrollment) error.enrollment = detail.enrollment as IrisEnrollment;
    throw error;
  }
  return body as T;
}

async function reviewerRequest<T>(
  path: string,
  token: string,
  init?: RequestInit,
): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
  });
  return parseApiResponse<T>(response);
}

export async function listDuplicateAlerts(
  token: string,
  status?: ReviewStatus,
  sortBy: AlertSort = "newest",
  limit = 100,
  offset = 0,
): Promise<DuplicateAlert[]> {
  const query = new URLSearchParams({
    sort_by: sortBy,
    limit: String(limit),
    offset: String(offset),
  });
  if (status) query.set("status", status);
  return reviewerRequest<DuplicateAlert[]>(`/api/v1/duplicate-alerts?${query}`, token);
}

export async function getOfficerDashboardSummary(token: string): Promise<OfficerDashboardSummary> {
  return reviewerRequest<OfficerDashboardSummary>("/api/v1/officer-dashboard/summary", token);
}

export async function getDuplicateAlert(token: string, alertId: number): Promise<DuplicateAlertDetail> {
  return reviewerRequest<DuplicateAlertDetail>(`/api/v1/duplicate-alerts/${alertId}`, token);
}

export async function updateDuplicateAlert(
  token: string,
  alertId: number,
  status: ReviewStatus,
  note: string,
  expectedStatus: ReviewStatus,
): Promise<DuplicateAlertDetail> {
  return reviewerRequest<DuplicateAlertDetail>(
    `/api/v1/duplicate-alerts/${alertId}/review`,
    token,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status, note, expected_status: expectedStatus }),
    },
  );
}

export async function runIrisMatching(token: string, enrollmentId: number): Promise<{
  matching_status: MatchingStatus;
  comparison_count: number;
  potential_match_count: number;
  ranked_candidates: RankedCandidate[];
}> {
  return reviewerRequest(`/api/v1/iris-enrollments/${enrollmentId}/match`, token, { method: "POST" });
}

export async function listRegistrations(): Promise<RegistrationSummary[]> {
  const response = await fetch(`${API_BASE_URL}/api/v1/registrations`);
  return parseApiResponse<RegistrationSummary[]>(response);
}

export async function listIrisEnrollments(registrationId: number): Promise<IrisEnrollment[]> {
  const response = await fetch(`${API_BASE_URL}/api/v1/registrations/${registrationId}/iris-enrollments`);
  return parseApiResponse<IrisEnrollment[]>(response);
}

export async function submitIrisImage(
  registrationId: number,
  eyeSide: "left" | "right",
  file: File,
  source: "manual" | "research_dataset",
  datasetName?: string,
  subjectReference?: string,
): Promise<IrisEnrollment> {
  const form = new FormData();
  form.set("eye_side", eyeSide);
  form.set("file", file);
  const endpoint = source === "manual"
    ? `${API_BASE_URL}/api/v1/registrations/${registrationId}/iris-enrollments`
    : `${API_BASE_URL}/api/v1/research-datasets/import`;
  if (source === "research_dataset") {
    form.set("registration_id", String(registrationId));
    form.set("dataset_name", datasetName || "");
    form.set("subject_reference", subjectReference || "");
  }
  const response = await fetch(endpoint, { method: "POST", body: form });
  return parseApiResponse<IrisEnrollment>(response);
}

export async function createRegistration(
  payload: RegistrationPayload,
): Promise<RegistrationResponse> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/v1/registrations`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch {
    throw new Error("The registration service is unavailable. Please try again.");
  }

  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(body?.detail || "Registration could not be completed.");
  }
  return body as RegistrationResponse;
}
