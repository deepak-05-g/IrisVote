import { useEffect, useState } from "react";
import type { FormEvent } from "react";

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
  onUnauthorized: () => void;
  onDeleted: (event: BiometricDeletionEvent) => void;
};

function messageFrom(error: unknown): string {
  return error instanceof Error ? error.message : "Biometric data request failed.";
}

function formatDate(value: string): string {
  return new Date(value).toLocaleString();
}

export default function BiometricDataDeletion({ token, onUnauthorized, onDeleted }: Props) {
  const [enrollmentId, setEnrollmentId] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [events, setEvents] = useState<BiometricDeletionEvent[]>([]);
  const [selectedEvent, setSelectedEvent] = useState<BiometricDeletionEventDetail | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const parsedEnrollmentId = Number(enrollmentId);
  const expectedConfirmation = `DELETE ${parsedEnrollmentId}`;

  async function refreshEvents() {
    const nextEvents = await listBiometricDeletionEvents(token, 50);
    setEvents(nextEvents);
  }

  useEffect(() => {
    let active = true;
    async function loadEvents() {
      try {
        const nextEvents = await listBiometricDeletionEvents(token, 50);
        if (active) setEvents(nextEvents);
      } catch (requestError) {
        if (!active) return;
        if (requestError instanceof IrisEnrollmentError && requestError.status === 401) {
          onUnauthorized();
        } else {
          setError(messageFrom(requestError));
        }
      }
    }
    void loadEvents();
    return () => {
      active = false;
    };
  }, [token, onUnauthorized]);

  async function showEvent(eventId: number) {
    setIsLoading(true);
    setError("");
    try {
      setSelectedEvent(await getBiometricDeletionEvent(token, eventId));
    } catch (requestError) {
      if (requestError instanceof IrisEnrollmentError && requestError.status === 401) {
        onUnauthorized();
      } else {
        setError(messageFrom(requestError));
      }
    } finally {
      setIsLoading(false);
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

    setIsLoading(true);
    setError("");
    setMessage("");
    try {
      const deleted = await deleteIrisEnrollmentBiometricData(
        token,
        parsedEnrollmentId,
        confirmation.trim(),
      );
      onDeleted(deleted);
      setEnrollmentId("");
      setConfirmation("");
      setMessage(
        `Deleted enrollment ${deleted.enrollment_reference}. Registration ` +
        `#${deleted.registration_reference} remains. Removed ${deleted.affected_alert_count} ` +
        `alert(s); preserved ${deleted.preserved_review_count} review record(s) in the audit archive.`,
      );
      let historyRefreshError = "";
      try {
        await refreshEvents();
      } catch (refreshError) {
        historyRefreshError = messageFrom(refreshError);
      }
      await showEvent(deleted.id);
      if (historyRefreshError) {
        setError(`Deletion succeeded, but the audit list could not be refreshed: ${historyRefreshError}`);
      }
    } catch (requestError) {
      if (requestError instanceof IrisEnrollmentError && requestError.status === 401) {
        onUnauthorized();
      } else {
        setError(messageFrom(requestError));
      }
    } finally {
      setIsLoading(false);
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
        {events.length === 0 ? (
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
