import { afterEach, describe, expect, it, vi } from "vitest";

import {
  createRegistration,
  getResearchImportSettings,
  IrisEnrollmentError,
  listIrisEnrollments,
  listRegistrations,
  reloadConflictingAlert,
  updateDuplicateAlert,
  updateOfficer,
  submitIrisImage,
} from "./api";
import { getApiBaseUrl } from "./config";

const registration = {
  synthetic_voter_id: "IV-TEST99",
};
const token = "synthetic-test-token";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("revision conflicts", () => {
  it("sends the reviewed revision and reloads the changed evidence without replaying the decision", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(Response.json({ detail: "This alert changed." }, { status: 409 }))
      .mockResolvedValueOnce(Response.json({ revision: 3, superseded_at: "2026-12-06T00:00:00Z" }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(updateDuplicateAlert(token, 7, "UNDER_REVIEW", "Synthetic review note.", "UNDER_REVIEW", 2))
      .rejects.toMatchObject({ status: 409 });
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).expected_revision).toBe(2);
    await expect(reloadConflictingAlert(token, 7)).resolves.toMatchObject({ revision: 3 });
    expect(fetchMock.mock.calls).toHaveLength(2);
    expect(fetchMock.mock.calls[1][1].method).toBeUndefined();
  });

  it("treats a concurrently deleted alert as unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ detail: "Gone" }, { status: 404 })));
    await expect(reloadConflictingAlert(token, 7)).resolves.toBeNull();
  });

  it("passes the account revision and surfaces an administrative conflict", async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ detail: "Account changed" }, { status: 409 }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(updateOfficer(token, "fixture", { is_active: false, expected_revision: 5 }))
      .rejects.toMatchObject({ status: 409, message: "The record changed or already exists. Refresh the current information." });
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).expected_revision).toBe(5);
  });
});

describe("frontend API error handling", () => {
  it("uses a development-only local default and same-origin production requests", () => {
    expect(getApiBaseUrl(undefined, "http://localhost:8000")).toBe(
      "http://localhost:8000",
    );
    expect(getApiBaseUrl(undefined, undefined)).toBe("");
    expect(getApiBaseUrl("http://127.0.0.1:8000/", undefined)).toBe(
      "http://127.0.0.1:8000",
    );
  });

  it("rejects API URLs containing credentials or invalid schemes", () => {
    expect(() => getApiBaseUrl("javascript:alert(1)", undefined)).toThrow(
      "VITE_API_URL must be an HTTP or HTTPS URL",
    );
    expect(() => getApiBaseUrl(
      "https://user:password@api.example.test",
      undefined,
    )).toThrow(
      "VITE_API_URL must be an HTTP or HTTPS URL",
    );
  });

  it("rejects explicitly configured off-device API origins", () => {
    expect(() => getApiBaseUrl("https://api.example.test", undefined)).toThrow("loopback interface");
  });

  it("preserves safe server validation messages and status codes", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({ detail: "Synthetic voter ID is already registered" }),
          { status: 409, headers: { "Content-Type": "application/json" } },
        ),
      ),
    );

    await expect(createRegistration(token, registration)).rejects.toMatchObject({
      name: "IrisEnrollmentError",
      message: "Synthetic voter ID is already registered",
      status: 409,
    });
  });

  it("reports API network failures without leaking browser internals", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    const request = createRegistration(token, registration);

    await expect(request).rejects.toBeInstanceOf(IrisEnrollmentError);
    await expect(request).rejects.toThrow(
      "IrisVote API is unavailable. Check your connection and try again.",
    );
  });

  it("rejects malformed successful responses instead of returning null", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response("not-json", { status: 201, headers: { "Content-Type": "text/plain" } }),
      ),
    );

    await expect(createRegistration(token, registration)).rejects.toMatchObject({
      message: "IrisVote API returned an invalid response.",
      status: 201,
    });
  });

  it("preserves saved enrollment details when matching fails after upload", async () => {
    const savedEnrollment = {
      id: 42,
      registration_id: 1,
      eye_side: "left",
      source: "manual",
      status: "PROCESSED",
      quality: null,
      algorithm_version: "synthetic-test-version",
      template_format_version: 1,
      failure_code: null,
      created_at: "2026-01-01T00:00:00Z",
    };
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            detail: {
              message: "Enrollment was saved; matching could not complete.",
              enrollment: savedEnrollment,
            },
          }),
          { status: 503, headers: { "Content-Type": "application/json" } },
        ),
      ),
    );
    const file = new File(["synthetic"], "synthetic.png", { type: "image/png" });
    const request = submitIrisImage(token, 1, "left", file, "manual");

    await expect(request).rejects.toMatchObject({
      message: "Enrollment was saved; matching could not complete.",
      status: 503,
      enrollment: { id: 42, status: "PROCESSED" },
    });
  });
});

describe("protected intake requests", () => {
  it("sends the officer token on registration, history and research settings requests", async () => {
    const mock = vi.fn(async (_url: string, _init: RequestInit) => Response.json([]));
    vi.stubGlobal("fetch", mock);
    await Promise.all([
      createRegistration(token, registration),
      listRegistrations(token),
      listIrisEnrollments(token, 8),
      getResearchImportSettings(token),
    ]);
    expect(mock.mock.calls.map(([url]) => new URL(url, "http://localhost").pathname)).toEqual([
      "/api/v1/registrations", "/api/v1/registrations",
      "/api/v1/registrations/8/iris-enrollments", "/api/v1/research-datasets/import-settings",
    ]);
    for (const [, init] of mock.mock.calls) {
      expect(new Headers(init.headers).get("Authorization")).toBe(`Bearer ${token}`);
    }
    expect(JSON.parse(String(mock.mock.calls[0][1].body))).toEqual(registration);
  });

  it("keeps local filenames out of upload bodies and carries only the approved research fields", async () => {
    const mock = vi.fn(async (_url: string, _init: RequestInit) => Response.json({}));
    vi.stubGlobal("fetch", mock);
    const file = new File(["fixture"], "local-subject-filename.png", { type: "image/png" });
    await submitIrisImage(token, 8, "right", file, "research_dataset", "approved-fixtures", "R-0123456789ABCDEF");
    const [url, init] = mock.mock.calls[0];
    expect(url).toMatch(/\/api\/v1\/research-datasets\/import$/);
    const form = init.body as FormData;
    expect(new Headers(init.headers).get("Authorization")).toBe(`Bearer ${token}`);
    expect((form.get("file") as File).name).toBe("iris.png");
    expect([...form.keys()].sort()).toEqual(["dataset_name", "eye_side", "file", "registration_id", "subject_reference"]);
    expect(form.get("dataset_name")).toBe("approved-fixtures");
  });

  it("keeps role denial visible to the calling page", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ detail: "Role denied." }, { status: 403 })));
    await expect(listIrisEnrollments(token, 8)).rejects.toMatchObject({ status: 403, message: "Your officer account cannot perform this action." });
  });

  it.each([401, 403, 409, 413, 422, 429, 500, 503])("redacts arbitrary server error content for HTTP %i", async (status) => {
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ detail: "PRIVATE_SYNTHETIC_VALUE" }, { status })));
    const error = await listIrisEnrollments(token, 8).catch((failure: unknown) => failure);
    expect(error).toMatchObject({ status });
    expect(String(error)).not.toContain("PRIVATE_SYNTHETIC_VALUE");
  });

  it("passes the current cursor and signal and preserves cancellation", async () => {
    const controller = new AbortController();
    controller.abort();
    const mock = vi.fn(async (_url: string, init: RequestInit) => {
      init.signal?.throwIfAborted();
      return Response.json([]);
    });
    vi.stubGlobal("fetch", mock);
    await expect(listRegistrations(token, { before: 12, search: "IV-PAGE", limit: 21, signal: controller.signal }))
      .rejects.toMatchObject({ name: "AbortError" });
    expect(mock.mock.calls[0][0]).toMatch(/before_id=12.*limit=21.*search=IV-PAGE/);
  });
});
