import type { Trace } from "./api";

export function fixtureFile({ frames }: Trace) {
  const prefix = "data:image/png;base64,";
  if (!frames[0]?.startsWith(prefix)) throw new Error("Invalid synthetic sample");
  const bytes = Uint8Array.from(atob(frames[0].slice(prefix.length)), c => c.charCodeAt(0));
  return new File([bytes], "generated-iris.png", { type: "image/png" });
}

export function failureReason(code: string | null) {
  switch (code) {
    case "LOW_QUALITY": return "Contrast is too low to distinguish the iris. Try a sharper, higher-contrast sample.";
    case "LOW_VALID_AREA": return "Too much of the iris is hidden or out of frame.";
    case "SEGMENTATION_FAILED": return "The pupil or iris boundary could not be located. Try a centered sample.";
    default: return "Insufficient usable features. Choose another synthetic image.";
  }
}
