import { afterEach, describe, expect, it, vi } from "vitest";

import {
  createRegistration,
  IrisEnrollmentError,
  submitIrisImage,
} from "./api";
import { getApiBaseUrl } from "./config";

const registration = {
  synthetic_voter_id: "IV-TEST99",
  full_name: "Synthetic Test",
  date_of_birth: "1990-01-01",
  address: "Synthetic test address",
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("frontend API error handling", () => {
  it("uses a development-only local default and same-origin production requests", () => {
    expect(getApiBaseUrl(undefined, "http://localhost:8000")).toBe(
      "http://localhost:8000",
    );
    expect(getApiBaseUrl(undefined, undefined)).toBe("");
    expect(getApiBaseUrl("https://api.example.test/", undefined)).toBe(
      "https://api.example.test",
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

    await expect(createRegistration(registration)).rejects.toMatchObject({
      name: "IrisEnrollmentError",
      message: "Synthetic voter ID is already registered",
      status: 409,
    });
  });

  it("reports API network failures without leaking browser internals", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    const request = createRegistration(registration);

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

    await expect(createRegistration(registration)).rejects.toMatchObject({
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
      dataset_name: null,
      status: "PROCESSED",
      quality: null,
      algorithm_version: "synthetic-test-version",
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
    const request = submitIrisImage(1, "left", file, "manual");

    await expect(request).rejects.toMatchObject({
      message: "Enrollment was saved; matching could not complete.",
      status: 503,
      enrollment: { id: 42, status: "PROCESSED" },
    });
  });
});
