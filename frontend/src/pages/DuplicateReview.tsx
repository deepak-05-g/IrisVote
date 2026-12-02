import { useState } from "react";
import type { FormEvent } from "react";

import { Button } from "../components/ui/button";
import {
  getDuplicateAlert,
  listDuplicateAlerts,
  runIrisMatching,
  updateDuplicateAlert,
  type DuplicateAlert,
  type DuplicateAlertDetail,
  type ReviewStatus,
} from "../lib/api";

const reviewStatuses: ReviewStatus[] = [
  "PENDING_REVIEW",
  "UNDER_REVIEW",
  "CONFIRMED_POTENTIAL_DUPLICATE",
  "DISMISSED",
  "ESCALATED",
];

export default function DuplicateReview() {
  const [tokenInput, setTokenInput] = useState("");
  const [reviewerToken, setReviewerToken] = useState("");
  const [alerts, setAlerts] = useState<DuplicateAlert[]>([]);
  const [selected, setSelected] = useState<DuplicateAlertDetail | null>(null);
  const [decision, setDecision] = useState<ReviewStatus>("UNDER_REVIEW");
  const [note, setNote] = useState("");
  const [enrollmentId, setEnrollmentId] = useState("");
  const [matchMessage, setMatchMessage] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  async function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const suppliedToken = tokenInput.trim();
    if (!suppliedToken) return;
    setIsLoading(true);
    setError("");
    try {
      const queue = await listDuplicateAlerts(suppliedToken);
      setReviewerToken(suppliedToken);
      setAlerts(queue);
      setSelected(null);
      setMessage(`Loaded ${queue.length} alert(s).`);
    } catch (requestError) {
      setReviewerToken("");
      setError(requestError instanceof Error ? requestError.message : "Reviewer authentication failed.");
    } finally {
      setIsLoading(false);
    }
  }

  async function openAlert(alertId: number) {
    setError("");
    setMessage("");
    try {
      const detail = await getDuplicateAlert(reviewerToken, alertId);
      setSelected(detail);
      setDecision(detail.status);
      setNote("");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not load alert details.");
    }
  }

  async function saveReview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || !reviewerToken) return;
    setIsLoading(true);
    setError("");
    setMessage("");
    try {
      const updated = await updateDuplicateAlert(reviewerToken, selected.id, decision, note);
      setSelected(updated);
      setNote("");
      setAlerts(await listDuplicateAlerts(reviewerToken));
      setMessage("Review decision and audit entry saved. No registration was changed.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Review decision could not be saved.");
    } finally {
      setIsLoading(false);
    }
  }

  async function retryMatching(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const id = Number(enrollmentId);
    if (!reviewerToken || !Number.isInteger(id) || id < 1) return;
    setIsLoading(true);
    setError("");
    setMatchMessage("");
    try {
      const result = await runIrisMatching(reviewerToken, id);
      setMatchMessage(
        `${result.matching_status}: ${result.comparison_count} template comparison(s); ${result.potential_match_count} potential candidate registration(s).`,
      );
      setAlerts(await listDuplicateAlerts(reviewerToken));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Matching could not be run.");
    } finally {
      setIsLoading(false);
    }
  }

  function disconnect() {
    setReviewerToken("");
    setTokenInput("");
    setAlerts([]);
    setSelected(null);
    setNote("");
    setMessage("");
    setError("");
  }

  return (
    <main className="registration-shell">
      <a className="back-link" href="/">← Back to IrisVote</a>
      <header className="registration-heading">
        <p className="eyebrow">Stage 4 · Human review</p>
        <h1>Review potential duplicate alerts.</h1>
        <p>Every result is a biometric similarity signal only. A potential duplicate requires officer investigation; it is not proof of fraud and never automatically changes a registration.</p>
      </header>

      <form className="review-access" onSubmit={connect}>
        <label className="full-width">Reviewer bearer token
          <input
            type="password"
            autoComplete="off"
            value={tokenInput}
            onChange={(event) => setTokenInput(event.target.value)}
            placeholder="Configured by the IrisVote administrator"
            required
          />
        </label>
        <Button type="submit" disabled={isLoading}>{isLoading ? "Connecting…" : "Load review queue"}</Button>
        {reviewerToken && <Button type="button" onClick={disconnect}>Disconnect</Button>}
        <small>Token is held in page memory only and is not saved in browser storage.</small>
      </form>

      {error && <p className="form-message error" role="alert">{error}</p>}
      {message && <p className="form-message success" role="status">{message}</p>}

      {reviewerToken && (
        <>
          <form className="review-matcher" onSubmit={retryMatching}>
            <label>Retry matching for enrollment ID
              <input
                type="number"
                min="1"
                value={enrollmentId}
                onChange={(event) => setEnrollmentId(event.target.value)}
                required
              />
            </label>
            <Button type="submit" disabled={isLoading || !enrollmentId}>Run authorized match</Button>
          </form>
          {matchMessage && <p className="form-message success" role="status">{matchMessage}</p>}

          <div className="review-layout">
            <section aria-labelledby="queue-title">
              <h2 id="queue-title">Potential duplicate queue</h2>
              {alerts.length === 0 ? <p>No potential duplicate alerts are available for review.</p> : (
                <ul className="review-list">
                  {alerts.map((alert) => (
                    <li key={alert.id}>
                      <button type="button" onClick={() => openAlert(alert.id)}>
                        <strong>Potential duplicate — requires officer investigation</strong>
                        <span>{alert.candidate_registration.synthetic_voter_id} · {alert.candidate_registration.full_name}</span>
                        <span>{(alert.score * 100).toFixed(2)}% normalized Hamming distance · {alert.eye_side} eye · {alert.status}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="review-detail" aria-labelledby="detail-title">
              <h2 id="detail-title">Alert details</h2>
              {!selected ? <p>Select an alert to inspect the two synthetic registration records and record an investigation decision.</p> : (
                <>
                  <p>Alert #{selected.id} · <strong>Potential duplicate — requires officer investigation</strong></p>
                  <div className="review-candidate">
                    <strong>Enrollment record</strong>
                    <span>{selected.query_registration.synthetic_voter_id} · {selected.query_registration.full_name} · {selected.query_registration.status}</span>
                  </div>
                  <div className="review-candidate">
                    <strong>Potential candidate record</strong>
                    <span>{selected.candidate_registration.synthetic_voter_id} · {selected.candidate_registration.full_name} · {selected.candidate_registration.status}</span>
                  </div>
                  <p>
                    Score (masked Hamming distance): {(selected.score * 100).toFixed(2)}% ·
                    Threshold: {(selected.threshold * 100).toFixed(2)}% ·
                    {selected.valid_bits.toLocaleString()} valid bits ·
                    {selected.eye_side} eye · angular shift {selected.angular_shift}
                  </p>
                  <p>Algorithm: {selected.algorithm_version}. Threshold is provisional and not validated against a research dataset.</p>
                  <form onSubmit={saveReview}>
                    <label>Review status
                      <select value={decision} onChange={(event) => setDecision(event.target.value as ReviewStatus)}>
                        {reviewStatuses.map((statusValue) => <option key={statusValue} value={statusValue}>{statusValue}</option>)}
                      </select>
                    </label>
                    <label>Review note
                      <textarea value={note} onChange={(event) => setNote(event.target.value)} maxLength={2000} required />
                    </label>
                    <Button type="submit" disabled={isLoading || !note.trim()}>Save review decision</Button>
                  </form>
                  <div className="review-history">
                    <strong>Audit history</strong>
                    {selected.review_history.length === 0 ? <p>No review actions recorded yet.</p> : (
                      <ul>
                        {selected.review_history.map((event) => (
                          <li key={event.id}>
                            {event.previous_status} → {event.new_status} by {event.reviewer_id} at {new Date(event.created_at).toLocaleString()}: {event.note}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </>
              )}
            </section>
          </div>
        </>
      )}
    </main>
  );
}
