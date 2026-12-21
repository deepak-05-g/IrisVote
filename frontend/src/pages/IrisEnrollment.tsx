import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import LocalLink from "../components/LocalLink";
import { OfficerAccess } from "../components/OfficerAccess";
import type { OfficerWorkspaceSession } from "../components/OfficerAccess";
import PageControls from "../components/PageControls";
import { useRead, useRequestScope, useSessionView } from "../lib/workflow";
import { Button } from "../components/ui/button";
import {
  getResearchImportSettings, getSample, type Sample, type Trace,
  getIrisMatchingStatus,
  IrisEnrollmentError,
  listIrisEnrollments,
  listRegistrations,
  submitIrisImage,
  type IrisEnrollment as IrisEnrollmentRecord,
} from "../lib/api";
import { fixtureFile, failureReason } from "../lib/syntheticIris";

const MAX_FILE_SIZE = 10 * 1024 * 1024;
const PAGE_SIZE = 20;
const ACCEPTED_TYPES = ["image/png", "image/jpeg"];

export function MatchingOutcome({ token, id, expire, view }: { token: string; id: number; view: Map<string, unknown>; expire: () => void }) {
  const query = useRead(String(id), (signal) => getIrisMatchingStatus(token, id, signal), expire);
  const result = query.data;
  const flagged = result?.matching_status === "MATCHED_REVIEW_REQUIRED";
  const completed = flagged || result?.matching_status === "NO_POTENTIAL_MATCH";
  const retry = !query.pending && !completed && result?.matching_status !== "MATCHING_FAILED";
  let title = "Checking for duplicates…";
  if (query.error) title = "Could not load the result. Check the status before trying another upload.";
  else if (flagged) title = "Possible duplicate · Review required";
  else if (completed) title = result?.comparison_count ? "No potential match" : "No earlier samples to compare for this eye";
  else if (result?.matching_status === "MATCHING_FAILED") title = "Matching failed. Open the dashboard to check this enrollment.";
  else if (result) title = "Matching is still pending.";
  return (
    <div className={`full-width outcome ${flagged ? "flagged" : ""}`} aria-live="polite">
      <strong>{title}</strong>
      {completed && result && <p>Samples compared · {result.comparison_count} &nbsp; / &nbsp; Possible duplicate records · {result.potential_match_count}</p>}
      {flagged && <p>Look for enrollment #{id} in the newest alerts. Both registrations remain unchanged.</p>}
      <div className="demo-links">
        {retry && <Button type="button" onClick={query.reload}>Refresh status</Button>}
        <LocalLink href="/duplicate-review" onClick={() => view.set("queue", { search: String(id), statusFilter: "ALL", sortBy: "newest", cursors: [], eye: "", currentOnly: true })}>Investigate alerts →</LocalLink>
        <LocalLink href="/register">New registration</LocalLink>
      </div>
    </div>
  );
}

function EnrollmentWorkspace({ access_token, officer, onUnauthorized, view }: OfficerWorkspaceSession) {
  const [picker, setPicker] = useSessionView(view, "registration-picker", { search: "", cursors: [] as number[], registrationId: "" });
  const [historyPage, setHistoryPage] = useSessionView(view, "enrollment-history", { registrationId: "", cursors: [] as number[] });
  const [eyeSide, setEyeSide] = useState<"left" | "right">("left");
  const [source, setSource] = useState<"manual" | "research_dataset">("manual");
  const [subjectReference, setSubjectReference] = useState("");
  const [trace, setTrace] = useState<Trace>();
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [result, setResult] = useState<IrisEnrollmentRecord | null>(null);
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const currentPreview = useRef("");
  const mounted = useRef(false);
  const requests = useRequestScope();
  const registrationQuery = useRead(JSON.stringify([picker.search, picker.cursors]), (signal) =>
    listRegistrations(access_token, { search: picker.search, before: picker.cursors.at(-1), limit: PAGE_SIZE + 1, signal }), onUnauthorized);
  const registrations = registrationQuery.data?.slice(0, PAGE_SIZE) ?? [];
  const selectedRegistrationId = registrations.some((item) => String(item.id) === picker.registrationId)
    ? picker.registrationId : String(registrations[0]?.id ?? "");
  const historyCursors = historyPage.registrationId === selectedRegistrationId ? historyPage.cursors : [];
  const history = useRead(selectedRegistrationId ? JSON.stringify([selectedRegistrationId, historyCursors]) : null, (signal) =>
    listIrisEnrollments(access_token, Number(selectedRegistrationId), { before: historyCursors.at(-1), limit: PAGE_SIZE + 1, signal }), onUnauthorized);
  const research = useRead(officer.role === "ADMIN" ? "research" : null,
    (signal) => getResearchImportSettings(access_token, signal), onUnauthorized);
  const datasetName = research.data?.dataset_name;
  const visibleRecords = history.data?.slice(0, PAGE_SIZE) ?? [];
  const nextHistory = (history.data?.length ?? 0) > PAGE_SIZE ? visibleRecords.at(-1)?.id : undefined;
  const busy = isSubmitting || isGenerating;

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (currentPreview.current) URL.revokeObjectURL(currentPreview.current);
      currentPreview.current = "";
    };
  }, []);

  function clearFile() {
    if (currentPreview.current) URL.revokeObjectURL(currentPreview.current);
    currentPreview.current = "";
    setFile(null);
    setPreviewUrl("");
  }

  function chooseFile(selected: File | undefined, fixture?: Trace) {
    setTrace(fixture);
    setError("");
    setResult(null);
    clearFile();
    if (!selected) return;
    if (!ACCEPTED_TYPES.includes(selected.type)) {
      setError("Choose a PNG or JPEG image.");
      return;
    }
    if (selected.size === 0 || selected.size > MAX_FILE_SIZE) {
      setError("Choose a non-empty image no larger than 10 MB.");
      return;
    }
    const objectUrl = URL.createObjectURL(selected);
    currentPreview.current = objectUrl;
    const image = new Image();
    image.onload = () => {
      if (currentPreview.current !== objectUrl) return;
      if (image.naturalWidth < 128 || image.naturalHeight < 128 || image.naturalWidth > 4096 || image.naturalHeight > 4096 || image.naturalWidth * image.naturalHeight > 16000000) {
        clearFile();
        setError("Choose an image with 128–4096 pixels per side and at most 16 million pixels.");
        return;
      }
      setFile(selected);
      setPreviewUrl(objectUrl);
    };
    image.onerror = () => {
      if (currentPreview.current !== objectUrl) return;
      clearFile();
      setError("The selected file is not a readable image.");
    };
    image.src = objectUrl;
  }

  async function generateImage(sample: Sample) {
    const request = requests.start("generate", true);
    if (!request) return;
    setIsGenerating(true);
    if (fileInputRef.current) fileInputRef.current.value = "";
    try {
      const fixture = await getSample(access_token, sample, request.signal);
      if (mounted.current && !request.signal.aborted) chooseFile(fixtureFile(fixture), fixture);
    } catch (cause) {
      if (cause instanceof IrisEnrollmentError && cause.status === 401) return onUnauthorized();
      if (mounted.current) setError("Could not generate a synthetic iris image.");
    } finally {
      if (requests.finish("generate", request)) setIsGenerating(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedRegistrationId || !file || busy) return;
    const request = requests.start("upload", true);
    if (!request) return;
    setIsSubmitting(true);
    setError("");
    setResult(null);
    try {
      const enrollment = await submitIrisImage(
        access_token,
        Number(selectedRegistrationId),
        eyeSide,
        file,
        source,
        datasetName ?? undefined,
        subjectReference.trim(),
        request.signal,
      );
      if (request.signal.aborted) return;
      setResult(enrollment);
      if (trace) view.set("trace", { trace, enrollment });
      setHistoryPage({ registrationId: selectedRegistrationId, cursors: [] });
      history.reload();
    } catch (requestError) {
      if (request.signal.aborted) return;
      if (requestError instanceof IrisEnrollmentError) {
        if (requestError.status === 401) {
          onUnauthorized();
          return;
        }
        setError(requestError.status === undefined ? "Connection lost. Check enrollment history before submitting this image again." : requestError.message);
        if (requestError.enrollment) {
          setResult(requestError.enrollment);
          setHistoryPage({ registrationId: selectedRegistrationId, cursors: [] });
        }
        history.reload();
      } else {
        setError("Iris processing could not be completed.");
      }
    } finally {
      if (requests.finish("upload", request)) {
      clearFile();
      setSubjectReference("");
      if (fileInputRef.current) fileInputRef.current.value = "";
      setIsSubmitting(false);
      }
    }
  }

  function changePicker(next: typeof picker) {
    clearFile();
    if (fileInputRef.current) fileInputRef.current.value = "";
    setError("");
    setResult(null);
    setPicker(next);
  }

  return (
    <>
      <section className="iris-upload-panel" aria-labelledby="upload-title">
        <h2 id="upload-title">New enrollment</h2>
        {error && <p className="form-message error" role="alert">{error}</p>}
        <label>Search synthetic registrations <input value={picker.search} maxLength={9} disabled={busy}
          onChange={(event) => changePicker({ search: event.target.value.toUpperCase().replace(/[^A-Z0-9-]/g, ""), registrationId: "", cursors: [] })} /></label>
        {!registrationQuery.pending && !registrationQuery.error && <PageControls label="Registration pages" cursors={picker.cursors}
          next={!busy && (registrationQuery.data?.length ?? 0) > PAGE_SIZE ? registrations.at(-1)?.id : undefined}
          onChange={(cursors) => { if (!busy) changePicker({ ...picker, cursors, registrationId: "" }); }} />}
        {research.error && <p role="alert">{research.error.message} <Button type="button" onClick={research.reload}>Reload import settings</Button></p>}
        {registrationQuery.pending ? <p role="status">Loading registrations…</p> : registrationQuery.error ? (
          <p role="alert">{registrationQuery.error.message} <Button type="button" onClick={registrationQuery.reload}>Reload registrations</Button></p>
        ) : registrations.length === 0 ? (
          <p role="status">{picker.search ? "No synthetic registrations match this search." : <>No registrations on this page. <LocalLink className="start-record" href="/register">Create a registration</LocalLink></>}</p>
        ) : registrations.length > 0 && (
          <form className="iris-enrollment-form" onSubmit={submit}>
            <label>Application
              <select value={selectedRegistrationId} onChange={(event) => changePicker({ ...picker, registrationId: event.target.value })} disabled={busy} required>
                {registrations.map((registration) => (
                  <option value={registration.id} key={registration.id}>
                    {registration.synthetic_voter_id}
                  </option>
                ))}
              </select>
            </label>
            <label>Eye side
              <select value={eyeSide} disabled={busy} onChange={(event) => { setEyeSide(event.target.value as "left" | "right"); setResult(null); }}>
                <option value="left">Left eye</option>
                <option value="right">Right eye</option>
              </select>
            </label>
            <label>Image source
              <select value={source} disabled={busy} onChange={(event) => {
                setResult(null);
                setSource(event.target.value as "manual" | "research_dataset");
                clearFile();
                setSubjectReference("");
                if (fileInputRef.current) fileInputRef.current.value = "";
              }}>
                <option value="manual">Synthetic image</option>
                {datasetName && <option value="research_dataset">Approved research dataset</option>}
              </select>
            </label>
            {source === "research_dataset" && (
              <>
                <label>Dataset code<input value={datasetName ?? ""} readOnly /></label>
                <label>Pseudonymous subject code<input value={subjectReference} onChange={(event) => setSubjectReference(event.target.value.toUpperCase())} pattern="R-[A-F0-9]{16}" maxLength={18} disabled={busy} required /></label>
              </>
            )}
            <label className="full-width">Iris image (PNG or JPEG, max 10 MB)
              <input ref={fileInputRef} type="file" accept="image/png,image/jpeg" onChange={(event) => chooseFile(event.target.files?.[0])} disabled={busy} />
            </label>
            {source === "manual" && (
              <div className="full-width">
                <div className="demo-links">
                  <Button type="button" onClick={() => void generateImage("A")} disabled={busy}>Use generated demo image A</Button>
                  <Button type="button" onClick={() => void generateImage("B")} disabled={busy}>Use sample B</Button>
                  <Button type="button" onClick={() => void generateImage("poor")} disabled={busy}>Low contrast</Button>
                </div>
                <p className="sample-hint">A and B use different textures. Low contrast demonstrates a failed quality check.</p>
              </div>
            )}
            {previewUrl && <div className="iris-preview full-width"><img src={previewUrl} alt="Selected iris image preview" /><span>Preview only · raw file is discarded after processing</span></div>}
            {result && <p className={`form-message ${result.status === "PROCESSED" ? "success" : "error"}`} role="status">
              Enrollment {result.id}: {result.status === "PROCESSED" ? "image processing completed." : "image processing failed."}
            </p>}
            {result?.status === "FAILED" && <p className="full-width">{failureReason(result.failure_code)}</p>}
            {result?.status === "PROCESSED" && trace && <LocalLink className="full-width" href="/pipeline">Explore processing stages →</LocalLink>}
            {result?.status === "PROCESSED" && <MatchingOutcome key={result.id} token={access_token} id={result.id} expire={onUnauthorized} view={view} />}
            <div className="form-actions">
              <Button type="submit" disabled={busy || !file || (source === "research_dataset" && (!datasetName || !/^R-[A-F0-9]{16}$/.test(subjectReference)))}>
                {isSubmitting ? "Processing…" : "Process image"}
              </Button>
              <small>Images with failed segmentation are recorded as failed attempts; no template is retained.</small>
            </div>
          </form>
        )}
      </section>

      <section className="iris-history" aria-labelledby="history-title">
        <h2 id="history-title">Enrollment history</h2>
        {history.pending ? <p role="status">Loading enrollment history…</p> : history.error ? (
          <p role="alert">{history.error.message} <Button type="button" onClick={history.reload}>Reload history</Button></p>
        ) : !visibleRecords.length ? <p>No iris enrollment attempts on this page.</p> : (
          <ul>
            {visibleRecords.map((record) => (
              <li key={record.id}>
                <div><strong>Enrollment {record.id}</strong><span>{record.eye_side} eye · {record.source === "research_dataset" ? "approved research dataset" : "test image"}</span></div>
                {record.failure_code && <small>{failureReason(record.failure_code)}</small>}
                <span className={`enrollment-status ${record.status.toLowerCase()}`}>{record.status}</span>
                {record.quality && <small>Valid normalized region: {(record.quality.valid_iris_fraction * 100).toFixed(1)}% · sharpness {record.quality.sharpness}</small>}
              </li>
            ))}
          </ul>
        )}
        {selectedRegistrationId && !history.pending && !history.error && <PageControls label="Enrollment history pages"
          cursors={historyCursors} next={busy ? undefined : nextHistory}
          onChange={(cursors) => { if (!busy) setHistoryPage({ registrationId: selectedRegistrationId, cursors }); }} />}
      </section>

      {officer.role === "ADMIN" && <section className="dataset-guidance" aria-labelledby="dataset-title">
        <p className="eyebrow">Research dataset testing</p>
        <h2 id="dataset-title">Use an appropriately licensed dataset.</h2>
        <p>Notre Dame’s <a href="https://cvrl.nd.edu/projects/data/" target="_blank" rel="noreferrer">ND Variable Iris Image Quality Release 2 (ND VII-Q R2)</a> page describes 4,466 near-infrared images from 203 eyes and provides a dataset license agreement. Access is controlled: review the agreement and obtain the required institutional authorization directly from CVRL before acquiring or using the images. This project does not download, redistribute, or include the dataset.</p>
        <p>An administrator can import individual images after the dataset is approved and explicitly configured. Use project-assigned pseudonyms and keep the dataset outside the Git repository.</p>
      </section>}
    </>
  );
}

export default function IrisEnrollment() {
  return (
    <main className="registration-shell">
      <LocalLink className="back-link" href="/">← Back to IrisVote</LocalLink>
      <header className="registration-heading">
        <p className="eyebrow">Registration intake</p>
        <h1>Iris enrollment</h1>
        <p>Generate a synthetic sample or choose a synthetic PNG or JPEG. The app discards the original after processing.</p>
      </header>
      <OfficerAccess intake>{(session) => <EnrollmentWorkspace {...session} />}</OfficerAccess>
    </main>
  );
}
