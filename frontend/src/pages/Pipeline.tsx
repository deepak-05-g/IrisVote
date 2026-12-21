import { useState } from "react";
import type { OfficerWorkspaceSession } from "../components/OfficerAccess";
import { Button } from "../components/ui/button";
import { getSample, type Trace, type IrisEnrollment } from "../lib/api";
import { useRead } from "../lib/workflow";
import { MatchingOutcome } from "./IrisEnrollment";
import LocalLink from "../components/LocalLink";

const stages = [
  ["Original sample", "Generated pixels form a repeatable pattern. No uploaded image is used here."],
  ["Grayscale", "OpenCV decodes the PNG as intensities. These fixtures are already monochrome."],
  ["Pupil detection", "The most circular dark contour near the center defines the inner boundary."],
  ["Iris boundary", "The Hough transform finds a circle around the pupil."],
  ["Segmentation", "Keep only the ring between the detected circles."],
  ["Rubber-sheet normalization", "Sample the ring along 256 angles and 64 radial positions to unwrap it."],
  ["Gabor response", "Brighter areas have stronger filter responses. Phase signs stay private."],
  ["Mask coverage", "Yellow cells have high usable coverage. Dark cells exclude glare and nearby features."],
];

export type LastTrace = { trace: Trace; enrollment: IrisEnrollment };

export function Pipeline({ access_token, view, onUnauthorized }: OfficerWorkspaceSession) {
  const saved = view.get("trace") as LastTrace | undefined;
  const [sample, setSample] = useState(saved?.trace.sample ?? "B");
  const same = saved?.trace.sample === sample;
  const query = useRead(same ? null : sample, signal => getSample(access_token, sample, signal), onUnauthorized);
  const frames = same ? saved.trace.frames : query.data?.frames;
  return <>
    <div className="form-actions">
      {(["A", "B"] as const).map(code => <Button key={code} aria-pressed={sample === code}
        onClick={() => setSample(code)}>Sample {code}</Button>)}
      <span>Generated images only · {same ? `Enrollment #${saved.enrollment.id}` : "Preview"}</span>
    </div>
    {query.pending && <p role="status">Processing sample…</p>}
    {query.error && <p role="alert">{query.error.message} <Button onClick={query.reload}>Retry</Button></p>}
    {frames && <div className="pipeline">
      {stages.map(([name, caption], i) => <article className="panel" key={name}>
        <div className="frame"><img alt={name} src={frames[i]} /></div>
        <h3><b>0{i + 1}</b> {name}</h3><p>{caption}</p>
      </article>)}
      <article className="panel"><h3><b>09</b> Same-eye comparison</h3>
        {same ? <MatchingOutcome key={saved.enrollment.id} id={saved.enrollment.id} token={access_token} expire={onUnauthorized} view={view} />
          : <p>Previewing a sample creates no record. <LocalLink href="/iris-enrollment">Enroll sample {sample}</LocalLink> to see the matching result here.</p>}
      </article>
    </div>}
  </>;
}
