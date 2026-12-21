import { describe, expect, it } from "vitest";
import { failureReason, fixtureFile } from "./syntheticIris";
import { generateId, showRecord, showAlert } from "./navigation";

describe("workspace navigation and samples", () => {
  it("retains the synthetic reference and clears stale cursors", () => {
    const view = new Map();
    showRecord(view, "IV-ABCDEF");
    expect(view.get("registration-picker")).toEqual({ search: "IV-ABCDEF", registrationId: "", cursors: [] });
    showAlert(view, 17);
    expect(view.get("queue")).toMatchObject({ search: "A-17", currentOnly: false, cursors: [] });
  });
  it("converts only a PNG source to a file", async () => {
    const file = fixtureFile({ sample: "A", frames: ["data:image/png;base64,YQ==", "ignored"] });
    expect(await file.text()).toBe("a");
    expect(() => fixtureFile({ sample: "B", frames: ["invalid"] })).toThrow();
  });
  it("explains quality failures without echoing unknown inputs", () => {
    expect(failureReason("LOW_QUALITY")).toContain("Contrast");
    expect(failureReason("private")).not.toContain("private");
  });
  it("creates IDs in the registration format", () => {
    Object.defineProperty(globalThis, "window", { value: { crypto: globalThis.crypto }, configurable: true });
    try { expect(generateId()).toMatch(/^IV-[A-F0-9]{6}$/); }
    finally { Reflect.deleteProperty(globalThis, "window"); }
  });
});
