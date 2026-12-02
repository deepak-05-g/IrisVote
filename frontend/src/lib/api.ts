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
