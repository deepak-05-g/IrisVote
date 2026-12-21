import { useState } from "react";
import LocalLink from "../components/LocalLink";
import { Button } from "../components/ui/button";
import type { OfficerWorkspaceSession } from "../components/OfficerAccess";
import { createRegistration, getIrisMatchingStatus, getOverview, getSample, IrisEnrollmentError,
  listRegistrations, submitIrisImage, type Sample } from "../lib/api";
import { failureReason, fixtureFile } from "../lib/syntheticIris";
import { useRead, useRequestScope, useSessionView } from "../lib/workflow";
import { generateId, showRecord } from "../lib/navigation";

const steps: [Sample, string, string][] = [
  ["A", "Establish the gallery", "Register sample A. In an empty session there should be no earlier left eyes."],
  ["B", "Try a different pattern", "Sample B should stay above the alert threshold against A."],
  ["A", "Repeat sample A", "A second A should flag the first registration for review."],
  ["poor", "Test the quality gate", "A flat image should fail the contrast check without saving a template."],
];
type Result = { voter: string; enrollment?: number; message: string };

export default function Demo({ access_token, view, onUnauthorized, officer }: OfficerWorkspaceSession) {
  const info = useRead("mode", signal => getOverview(access_token, signal), onUnauthorized);
  const [results, save] = useSessionView<Result[]>(view, "walkthrough", []);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const requests = useRequestScope();
  const viewer = officer.role === "VIEWER";

  async function run(sample?: Sample) {
    const req = requests.start("scenario", true);
    if (!req) return;
    const { signal } = req;
    setBusy(true);
    setNotice("");
    let voter = "";
    let enrollment: number | undefined;
    try {
      if (!sample) {
        await listRegistrations(access_token, { limit: 1, signal });
        setNotice("The server allowed intake access for this account.");
        return;
      }
      const trace = await getSample(access_token, sample, signal);
      const record = await createRegistration(access_token, { synthetic_voter_id: generateId() }, signal);
      voter = record.synthetic_voter_id;
      const saved = await submitIrisImage(access_token, record.id, "left", fixtureFile(trace), "manual", undefined, undefined, signal);
      enrollment = saved.id;
      if (signal.aborted) return;
      view.set("trace", { trace, enrollment: saved });
      const result = await getIrisMatchingStatus(access_token, saved.id, signal);
      const message = result.matching_status === "NO_POTENTIAL_MATCH"
        ? result.comparison_count ? "No potential match" : "No earlier samples"
        : result.matching_status === "MATCHED_REVIEW_REQUIRED" ? "Review required" : result.matching_status;
      if (!signal.aborted) save([...results, { voter, enrollment,
        message: `${message} · ${result.comparison_count} compared · ${result.potential_match_count} flagged` }]);
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof IrisEnrollmentError) {
        if (error.status === 401) return onUnauthorized();
        if (error.status === 403 && !sample) return setNotice("Access denied (403). VIEWER cannot open registration intake.");
        if (error.enrollment?.status === "FAILED") {
          save([...results, { voter, enrollment: error.enrollment.id, message: failureReason(error.enrollment.failure_code) }]);
          return;
        }
        setNotice([voter, error.message, voter && "Check Records before trying again."].filter(Boolean).join(" · "));
      } else setNotice("Could not complete this step. Check Records before retrying.");
    } finally {
      if (requests.finish("scenario", req)) setBusy(false);
    }
  }

  if (info.error) return <p role="alert">{info.error.message} <Button onClick={info.reload}>Reload</Button></p>;
  if (!info.data) return <p role="status">Checking session…</p>;
  if (!info.data.disposable) return <section className="panel"><h2>Launch an isolated session</h2>
    <p>Run <code>Start-Demo.bat</code> from the project folder. Open the address printed there, choose Launch Demo, then use the temporary reviewer login.</p>
    <p>Guided scenarios run only in the launcher's disposable workspace.</p></section>;
  return <>
    <p>Run the four left-eye trials in order. Each button creates a fictional registration and submits a generated image. For a fresh session, stop the launcher with Ctrl+C and reopen Start-Demo.bat.</p>
    {!results.length && !viewer && info.data.counts.total_registrations > 0 && <p className="warning">This session already contains records. Earlier samples can change the results.</p>}
    <ol className="guide">
      {steps.map(([sample, title, text], i) => <li className="panel" key={title}><div>
        <h2>{title}</h2><p>{text}</p>
        {results[i] && <div className="outcome" role="status">
          <LocalLink href="/iris-enrollment" onClick={() => showRecord(view, results[i].voter)}>{results[i].voter}</LocalLink>
          {" · "}#{results[i].enrollment} · {results[i].message}
          {i === Math.min(results.length-1,2) && view.has("trace") && <p><LocalLink href="/pipeline">See processing stages</LocalLink></p>}
        </div>}
      </div>
      {!viewer && !results[i] && <Button disabled={busy || i !== results.length} onClick={() => void run(sample)}>
        {busy && results.length === i ? "Processing…" : sample === "poor" ? "Test low contrast" : `Run sample ${sample}`}</Button>}</li>)}
      <li className="panel"><div><h2>Investigate and record a decision</h2>
        <p>Open the alert linking the third record to the first. Select Under review, add a fictional note of at least ten characters and save. Follow the decision in <LocalLink href="/audit">Audit history</LocalLink>.</p></div>
        <LocalLink className="iv-button" href="/duplicate-review" onClick={() => view.delete("queue")}>Investigate</LocalLink></li>
      <li className="panel"><div><h2>Verify read-only access</h2><p>Sign out, sign in as viewer using the launcher and return here. Check intake access and inspect the review queue.</p></div>
        <Button disabled={busy} onClick={() => void run()}>Check my access</Button></li>
    </ol>
    {notice && <p className="form-message warning" role="status">{notice}</p>}
  </>;
}
