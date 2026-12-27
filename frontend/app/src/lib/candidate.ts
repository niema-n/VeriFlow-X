import type { Candidate } from "./capture";
import type { CaptureAnalysis } from "./schemas";

export function toCandidate(blob: Blob, analysis: CaptureAnalysis, extra: Partial<Candidate> & Pick<Candidate, "source" | "manual">): Candidate {
  return {
    id: crypto.randomUUID(), blob, url: URL.createObjectURL(blob), width: analysis.width, height: analysis.height,
    corners: analysis.corners, detected: analysis.corners !== null, dpi: analysis.estimated_dpi, warnings: analysis.warnings, ...extra,
  };
}
