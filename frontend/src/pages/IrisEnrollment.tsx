import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { Button } from "../components/ui/button";
import {
  IrisEnrollmentError,
  listIrisEnrollments,
  listRegistrations,
  submitIrisImage,
  type IrisEnrollment as IrisEnrollmentRecord,
  type RegistrationSummary,
} from "../lib/api";

const MAX_FILE_SIZE = 10 * 1024 * 1024;
const ACCEPTED_TYPES = ["image/png", "image/jpeg"];

export default function IrisEnrollment() {
  const [registrations, setRegistrations] = useState<RegistrationSummary[]>([]);
  const [registrationId, setRegistrationId] = useState("");
  const [eyeSide, setEyeSide] = useState<"left" | "right">("left");
  const [source, setSource] = useState<"manual" | "research_dataset">("manual");
  const [datasetName, setDatasetName] = useState("");
  const [subjectReference, setSubjectReference] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [records, setRecords] = useState<IrisEnrollmentRecord[]>([]);
  const [result, setResult] = useState<IrisEnrollmentRecord | null>(null);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const selectedRegistrationId = registrationId || (registrations[0] ? String(registrations[0].id) : "");

  useEffect(() => {
    let active = true;
    listRegistrations()
      .then((items) => {
        if (active) {
          setRegistrations(items);
        }
      })
      .catch((requestError: unknown) => {
        if (active) setError(requestError instanceof Error ? requestError.message : "Could not load registrations.");
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!selectedRegistrationId) return;
    let active = true;
    listIrisEnrollments(Number(selectedRegistrationId))
      .then((items) => { if (active) setRecords(items); })
      .catch((requestError: unknown) => {
        if (active) setError(requestError instanceof Error ? requestError.message : "Could not load enrollment history.");
      });
    return () => { active = false; };
  }, [selectedRegistrationId]);

  useEffect(() => {
    if (!previewUrl) return;
    return () => URL.revokeObjectURL(previewUrl);
  }, [previewUrl]);

  function chooseFile(selected: File | undefined) {
    setError("");
    setResult(null);
    if (!selected) {
      setFile(null);
      setPreviewUrl("");
      return;
    }
    if (!ACCEPTED_TYPES.includes(selected.type)) {
      setFile(null);
      setPreviewUrl("");
      setError("Choose a PNG or JPEG image.");
      return;
    }
    if (selected.size === 0 || selected.size > MAX_FILE_SIZE) {
      setFile(null);
      setPreviewUrl("");
      setError("Choose a non-empty image no larger than 10 MB.");
      return;
    }
    const objectUrl = URL.createObjectURL(selected);
    const image = new Image();
    image.onload = () => {
      if (image.naturalWidth < 128 || image.naturalHeight < 128 || image.naturalWidth > 4096 || image.naturalHeight > 4096 || image.naturalWidth * image.naturalHeight > 16000000) {
        setFile(null);
        setPreviewUrl("");
        URL.revokeObjectURL(objectUrl);
        setError("Image dimensions must be between 128×128 and 4096×4096 pixels.");
        return;
      }
      setFile(selected);
      setPreviewUrl(objectUrl);
    };
    image.onerror = () => {
      URL.revokeObjectURL(objectUrl);
      setFile(null);
      setPreviewUrl("");
      setError("The selected file is not a readable image.");
    };
    image.src = objectUrl;
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedRegistrationId || !file || isSubmitting) return;
    setIsSubmitting(true);
    setError("");
    setResult(null);
    try {
      const enrollment = await submitIrisImage(
        Number(selectedRegistrationId),
        eyeSide,
        file,
        source,
        datasetName.trim(),
        subjectReference.trim(),
      );
      setResult(enrollment);
      setRecords((current) => [enrollment, ...current]);
      setFile(null);
      setPreviewUrl("");
      if (fileInputRef.current) fileInputRef.current.value = "";
    } catch (requestError) {
      if (requestError instanceof IrisEnrollmentError) {
        setError(requestError.message);
        if (requestError.enrollment) {
          setResult(requestError.enrollment);
          setRecords((current) => [requestError.enrollment!, ...current]);
        }
      } else {
        setError(requestError instanceof Error ? requestError.message : "Iris processing could not be completed.");
      }
    } finally {
      setFile(null);
      setPreviewUrl("");
      if (fileInputRef.current) fileInputRef.current.value = "";
      setIsSubmitting(false);
    }
  }

  return (
    <main className="registration-shell">
      <a className="back-link" href="/">← Back to IrisVote</a>
      <header className="registration-heading">
        <p className="eyebrow">Stage 3 · Iris enrollment</p>
        <h1>Process a consented iris image.</h1>
        <p>Use research or consented test images captured for iris recognition. Ordinary webcam photos are not suitable. Raw uploads are not retained after processing.</p>
      </header>

      <section className="iris-upload-panel" aria-labelledby="upload-title">
        <h2 id="upload-title">New enrollment</h2>
        {isLoading ? <p role="status">Loading registrations…</p> : registrations.length === 0 ? (
          <p role="status">Create a synthetic voter registration before enrolling an iris image.</p>
        ) : (
          <form className="iris-enrollment-form" onSubmit={submit}>
            <label>Application
              <select value={selectedRegistrationId} onChange={(event) => setRegistrationId(event.target.value)} required>
                {registrations.map((registration) => (
                  <option value={registration.id} key={registration.id}>
                    {registration.synthetic_voter_id} · {registration.full_name}
                  </option>
                ))}
              </select>
            </label>
            <label>Eye side
              <select value={eyeSide} onChange={(event) => setEyeSide(event.target.value as "left" | "right")}>
                <option value="left">Left eye</option>
                <option value="right">Right eye</option>
              </select>
            </label>
            <label>Image source
              <select value={source} onChange={(event) => setSource(event.target.value as "manual" | "research_dataset")}>
                <option value="manual">Consented test image</option>
                <option value="research_dataset">Licensed research dataset</option>
              </select>
            </label>
            {source === "research_dataset" && (
              <>
                <label>Dataset name<input value={datasetName} onChange={(event) => setDatasetName(event.target.value)} maxLength={120} required /></label>
                <label>Dataset subject reference<input value={subjectReference} onChange={(event) => setSubjectReference(event.target.value)} maxLength={120} required /></label>
              </>
            )}
            <label className="full-width">Iris image (PNG or JPEG, max 10 MB)
              <input ref={fileInputRef} type="file" accept="image/png,image/jpeg" onChange={(event) => chooseFile(event.target.files?.[0])} disabled={isSubmitting} required />
            </label>
            {previewUrl && <div className="iris-preview full-width"><img src={previewUrl} alt="Selected iris image preview" /><span>Preview only · raw file is discarded after processing</span></div>}
            {error && <p className="form-message error" role="alert">{error}</p>}
            {result && <p className={`form-message ${result.status === "PROCESSED" ? "success" : "error"}`} role="status">
              Enrollment {result.id}: {result.status === "PROCESSED" ? "image processing completed." : `processing failed (${result.failure_code}).`}
            </p>}
            <div className="form-actions">
              <Button type="submit" disabled={isSubmitting || !file || (source === "research_dataset" && (!datasetName.trim() || !subjectReference.trim()))}>
                {isSubmitting ? "Processing…" : "Process image"}
              </Button>
              <small>Images with failed segmentation are recorded as failed attempts; no template is retained.</small>
            </div>
          </form>
        )}
      </section>

      <section className="iris-history" aria-labelledby="history-title">
        <h2 id="history-title">Enrollment history</h2>
        {!records.length ? <p>No iris enrollment attempts for this application yet.</p> : (
          <ul>
            {records.map((record) => (
              <li key={record.id}>
                <div><strong>Enrollment {record.id}</strong><span>{record.eye_side} eye · {record.source === "research_dataset" ? record.dataset_name : "consented test image"}</span></div>
                <span className={`enrollment-status ${record.status.toLowerCase()}`}>{record.status}</span>
                {record.quality && <small>Valid normalized region: {(record.quality.valid_iris_fraction * 100).toFixed(1)}% · sharpness {record.quality.sharpness}</small>}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="dataset-guidance" aria-labelledby="dataset-title">
        <p className="eyebrow">Research dataset testing</p>
        <h2 id="dataset-title">Use an appropriately licensed dataset.</h2>
        <p>Notre Dame’s <a href="https://cvrl.nd.edu/projects/data/" target="_blank" rel="noreferrer">ND Variable Iris Image Quality Release 2 (ND VII-Q R2)</a> page describes 4,466 near-infrared images from 203 eyes and provides a dataset license agreement. Access is controlled: review the agreement and obtain the required institutional authorization directly from CVRL before acquiring or using the images. This project does not download, redistribute, or include the dataset.</p>
        <p>After obtaining permission, import individual images above using “Licensed research dataset” and retain the dataset’s subject reference only for your authorized research workflow. Keep the dataset outside the Git repository.</p>
      </section>
    </main>
  );
}
