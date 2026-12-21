import { useState } from "react";
import type { FormEvent } from "react";

import PageControls from "./PageControls";
import { useRead, useRequestScope, useSessionView } from "../lib/workflow";
import { Button } from "./ui/button";
import {
  deleteIrisEnrollmentBiometricData,
  getBiometricDeletionEvent,
  IrisEnrollmentError,
  listBiometricDeletionEvents,
  type BiometricDeletionEvent,
  type BiometricDeletionEventDetail,
} from "../lib/api";

type Props = {
  token: string;
  view: Map<string, unknown>;
  onUnauthorized: () => void;
  onDeleted: (event: BiometricDeletionEvent) => void;
};

function messageFrom(error: unknown): string {
  return error instanceof IrisEnrollmentError ? error.message : "Biometric data request failed.";
}

function formatDate(value: string): string {
  return new Date(value).toLocaleString();
}

export default function BiometricDataDeletion({ token, onUnauthorized, onDeleted, view }: Props) {
  const [enrollmentId, setEnrollmentId] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [selectedEvent, setSelectedEvent] = useState<BiometricDeletionEventDetail | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const parsedEnrollmentId = Number(enrollmentId);
  const expectedConfirmation = `DELETE ${parsedEnrollmentId}`;

  const requests = useRequestScope();
  const [cursors, setCursors] = useSessionView(view, "deletion-audit", [] as number[]);
  const audit = useRead(JSON.stringify(cursors), (signal) =>
    listBiometricDeletionEvents(token, { before: cursors.at(-1), limit: 21, signal }), onUnauthorized);
  const events = audit.data?.slice(0, 20) ?? [];

  async function showEvent(eventId: number) {
    const request = requests.start("detail");
    if (!request) return;
    setSelectedEvent(null);
    setError("");
    try {
      const detail = await getBiometricDeletionEvent(token, eventId, request.signal);
      if (!request.signal.aborted) setSelectedEvent(detail);
    } catch (error) {
      if (request.signal.aborted) return;
      if (error instanceof IrisEnrollmentError && error.status === 401) onUnauthorized();
      else setError(messageFrom(error));
    } finally {
      requests.finish("detail", request);
    }
  }

  async function submitDeletion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (
      !Number.isSafeInteger(parsedEnrollmentId)
      || parsedEnrollmentId < 1
      || confirmation.trim() !== expectedConfirmation
      || isLoading
    ) {
      return;
    }
    if (!window.confirm(
      `Permanently remove biometric data for enrollment ${parsedEnrollmentId}? ` +
      "The voter registration will remain. Matching scores and alerts will be deleted; review audit notes will be preserved.",
    )) {
      return;
    }

    const request = requests.start("delete", true);
    if (!request) return;
    requests.cancel("detail");
    setSelectedEvent(null);
    setIsLoading(true);
    setError("");
    setMessage("");
    try {
      const deleted = await deleteIrisEnrollmentBiometricData(
        token,
        parsedEnrollmentId,
        confirmation.trim(),
        request.signal,
      );
      if (request.signal.aborted) return;
      onDeleted(deleted);
      setEnrollmentId("");
      setConfirmation("");
      setMessage(
        `Deleted enrollment ${deleted.enrollment_reference}. Registration ` +
        `#${deleted.registration_reference} remains. Removed ${deleted.affected_alert_count} ` +
        `alert(s); preserved ${deleted.preserved_review_count} review record(s) in the audit archive.`,
      );
      setCursors([]);
      audit.reload();
      await showEvent(deleted.id);
    } catch (requestError) {
      if (request.signal.aborted) return;
      audit.reload();
      if (requestError instanceof IrisEnrollmentError && requestError.status === 401) {
        onUnauthorized();
      } else {
        setError(messageFrom(requestError));
      }
    } finally {
      if (requests.finish("delete", request)) setIsLoading(false);
    }
  }

  return (
    <section className="biometric-data-management" aria-labelledby="biometric-data-title">
      <div className="dashboard-section-heading">
        <div>
          <p className="eyebrow">Administrator only</p>
          <h2 id="biometric-data-title">Biometric data retention</h2>
        </div>
      </div>
      <p className="officer-management-intro">
        Delete one enrollment at a time. This removes its encrypted template and
        associated match results and alerts; it never deletes the voter registration.
        Review decision notes are retained in a restricted audit archive. Uploaded
        source images are not stored by IrisVote.
      </p>

      {error && <p className="form-message error" role="alert">{error}</p>}
      {message && <p className="form-message success" role="status">{message}</p>}

      <form className="biometric-deletion-form" onSubmit={(event) => void submitDeletion(event)}>
        <label htmlFor="biometric-enrollment-id">Enrollment ID
          <input
            id="biometric-enrollment-id"
            type="number"
            min="1"
            step="1"
            value={enrollmentId}
            onChange={(event) => {
              setEnrollmentId(event.target.value);
              setConfirmation("");
            }}
            required
          />
        </label>
        <label htmlFor="biometric-deletion-confirmation">
          Type <code>{expectedConfirmation}</code> to confirm
          <input
            id="biometric-deletion-confirmation"
            value={confirmation}
            onChange={(event) => setConfirmation(event.target.value)}
            autoComplete="off"
            required
          />
        </label>
        <Button
          type="submit"
          disabled={
            isLoading
            || !Number.isSafeInteger(parsedEnrollmentId)
            || parsedEnrollmentId < 1
            || confirmation.trim() !== expectedConfirmation
          }
        >
          {isLoading ? "Processing…" : "Delete biometric data"}
        </Button>
      </form>

      <div className="biometric-deletion-history" aria-busy={isLoading}>
        <h3>Deletion audit history</h3>
        {audit.error ? <p role="alert">{audit.error.message} <Button type="button" onClick={audit.reload}>Reload deletion history</Button></p> : audit.pending ? <p role="status">Loading deletion history…</p> : events.length === 0 ? (
          <p className="dashboard-empty" role="status">No biometric data deletions have been recorded.</p>
        ) : (
          <ul>
            {events.map((event) => (
              <li key={event.id}>
                <span>
                  Enrollment #{event.enrollment_reference} · registration #{event.registration_reference}
                  · {event.officer_name} · {formatDate(event.created_at)}
                </span>
                <Button
                  type="button"
                  disabled={isLoading}
                  onClick={() => void showEvent(event.id)}
                >
                  View preserved review history
                </Button>
              </li>
            ))}
          </ul>
        )}
        {!audit.pending && !audit.error && <PageControls label="Deletion audit pages" cursors={cursors}
          next={!isLoading && (audit.data?.length ?? 0) > 20 ? events.at(-1)?.id : undefined}
          onChange={(next) => { if (!isLoading) { requests.cancel("detail"); setSelectedEvent(null); setCursors(next); } }} />}
      </div>

      {selectedEvent && (
        <section className="biometric-deletion-archive" aria-label="Preserved review history">
          <h3>Audit event #{selectedEvent.id}</h3>
          <p>
            {selectedEvent.affected_alert_count} related alert(s);{" "}
            {selectedEvent.preserved_review_count} preserved review record(s).
            No match scores or template data are included.
          </p>
          {selectedEvent.preserved_reviews.length === 0 ? (
            <p>No review actions were associated with the deleted enrollment.</p>
          ) : (
            <ol>
              {selectedEvent.preserved_reviews.map((review) => (
                <li key={review.review_reference}>
                  <strong>Alert #{review.alert_reference}: {review.previous_status} → {review.new_status}</strong>
                  <span>{review.reviewer_id} · {formatDate(review.created_at)}</span>
                  <p>{review.note}</p>
                </li>
              ))}
            </ol>
          )}
        </section>
      )}
    </section>
  );
}
