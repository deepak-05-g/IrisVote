import { formatDate } from "../lib/dates";
import { useState } from "react";
import type { FormEvent } from "react";

import { OfficerAccess } from "../components/OfficerAccess";
import type { OfficerWorkspaceSession } from "../components/OfficerAccess";
import { Button } from "../components/ui/button";
import BiometricDataDeletion from "../components/BiometricDataDeletion";

import PageControls from "../components/PageControls";
import { useRead, useRequestScope, useSessionView } from "../lib/workflow";
import {
  IrisEnrollmentError,
  getDuplicateAlert,
  getIrisMatchingStatus,
  getOfficerDashboardSummary,
  listDuplicateAlerts,
  reloadConflictingAlert,
  REVIEW_HISTORY_PAGE_SIZE,
  REVIEW_STATUS_OPTIONS,
  REVIEW_STATUS_TRANSITIONS,
  runIrisMatching,
  updateDuplicateAlert,
  type AlertSort,
  type BiometricDeletionEvent,
  type DuplicateAlertDetail,
  type OfficerDashboardSummary,
  type ReviewStatus,
} from "../lib/api";

type StatusFilter = ReviewStatus | "ALL";
const MIN_REVIEW_NOTE_LENGTH = 10;
const ALERT_PAGE_SIZE = 20;

function getErrorMessage(error: unknown, fallback: string): string {
  return error instanceof IrisEnrollmentError ? error.message : fallback;
}

function formatStatus(status: string): string {
  if (status === "CONFIRMED_POTENTIAL_DUPLICATE") {
    return "Confirmed potential duplicate — further investigation required";
  }
  return status.replaceAll("_", " ").toLowerCase().replace(/^./, (letter) => letter.toUpperCase());
}


function availableStatuses(current: ReviewStatus): ReviewStatus[] {
  return REVIEW_STATUS_OPTIONS
    .map((option) => option.value)
    .filter((status) => status === current || REVIEW_STATUS_TRANSITIONS[current].includes(status));
}

function actionLabel(status: ReviewStatus, current: ReviewStatus): string {
  if (status === current) return "Save review note";
  if (status === "UNDER_REVIEW") return "Start or resume investigation";
  if (status === "CONFIRMED_POTENTIAL_DUPLICATE") return "Confirm for further investigation";
  if (status === "DISMISSED") return "Dismiss alert";
  return "Escalate alert";
}

function summaryCards(summary: OfficerDashboardSummary) {
  return [
    { label: "Total registrations", value: summary.total_registrations },
    { label: "Iris enrollments", value: summary.total_iris_enrollments },
    { label: "All duplicate alerts", value: summary.total_duplicate_alerts },
    { label: "Pending review", value: summary.pending_review_alerts },
    { label: "Under review", value: summary.under_review_alerts },
    { label: "Dismissed", value: summary.dismissed_alerts },
    { label: "Escalated", value: summary.escalated_alerts },
    { label: "Confirmed potential duplicates", value: summary.confirmed_potential_duplicate_alerts },
  ];
}

function DashboardWorkspace({ access_token: accessToken, officer, onUnauthorized, view }: OfficerWorkspaceSession) {
  const [{ statusFilter, sortBy, cursors, search, eye, currentOnly }, setQueue] = useSessionView(view, "queue", {
    search: "", eye: "", currentOnly: true, statusFilter: "ALL" as StatusFilter, sortBy: "newest" as AlertSort, cursors: [] as number[],
  });
  const filter = statusFilter === "ALL" ? undefined : statusFilter;
  const before = cursors.at(-1);
  const queue = useRead(JSON.stringify([statusFilter, sortBy, before, search, eye, currentOnly]), (signal) =>
    listDuplicateAlerts(accessToken, filter, sortBy, { before, search, eye, currentOnly, limit: ALERT_PAGE_SIZE + 1, signal }), onUnauthorized);
  const overview = useRead("overview", (signal) => getOfficerDashboardSummary(accessToken, signal), onUnauthorized);
  const summary = overview.data ?? null;
  const alerts = queue.data?.slice(0, ALERT_PAGE_SIZE) ?? [];
  const nextAlert = (queue.data?.length ?? 0) > ALERT_PAGE_SIZE ? alerts.at(-1)?.id : undefined;

  const [selected, setSelected] = useState<DuplicateAlertDetail | null>(null);
  const [historyCursors, setHistoryCursors] = useState<number[]>([]);
  const historyBefore = historyCursors.at(-1);
  const alertHistory = useRead(selected && historyBefore ? `${selected.id}/${historyBefore}` : null,
    (signal) => getDuplicateAlert(accessToken, selected!.id, signal, historyBefore), onUnauthorized);
  const historyRows = historyBefore ? alertHistory.data?.review_history : selected?.review_history;
  const reviewHistory = historyRows?.slice(-REVIEW_HISTORY_PAGE_SIZE) ?? [];
  const [decision, setDecision] = useState<ReviewStatus>("UNDER_REVIEW");
  const [note, setNote] = useState("");
  const [enrollmentId, setEnrollmentId] = useState("");
  const [matchMessage, setMatchMessage] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [isDetailLoading, setIsDetailLoading] = useState(false);
  const requests = useRequestScope();

  function handleRequestError(requestError: unknown, fallback: string) {
    if (requestError instanceof IrisEnrollmentError && requestError.status === 401) onUnauthorized();
    else setError(getErrorMessage(requestError, fallback));
  }

  function refreshDashboard() {
    overview.reload();
    queue.reload();
  }

  function changeQueue(next: { search?: string; eye?: string; currentOnly?: boolean; statusFilter: StatusFilter; sortBy: AlertSort; cursors: number[] }) {
    requests.cancel("detail");
    setIsDetailLoading(false);
    setSelected(null);
    setHistoryCursors([]);
    setNote("");
    setError("");
    setQueue({ search, eye, currentOnly, ...next });
  }

  async function openAlert(alertId: number) {
    const request = requests.start("detail");
    if (!request) return;
    setSelected(null);
    setHistoryCursors([]);
    setNote("");
    setIsDetailLoading(true);
    setError("");
    setMessage("");
    try {
      const detail = await getDuplicateAlert(accessToken, alertId, request.signal);
      if (request.signal.aborted) return;
      setSelected(detail);
      setDecision(detail.status);
    } catch (requestError) {
      if (!request.signal.aborted) handleRequestError(requestError, "Could not load alert details.");
    } finally {
      if (requests.finish("detail", request)) setIsDetailLoading(false);
    }
  }

  async function saveReview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || selected.superseded_at || isLoading || note.trim().length < MIN_REVIEW_NOTE_LENGTH) return;
    if (decision !== selected.status && !window.confirm(`Record "${formatStatus(decision)}" for alert #${selected.id}?`)) return;
    const request = requests.start("mutation", true);
    if (!request) return;
    setIsLoading(true);
    setError("");
    setMessage("");
    try {
      const updated = await updateDuplicateAlert(accessToken, selected.id, decision, note.trim(), selected.status, selected.revision, request.signal);
      if (request.signal.aborted) return;
      setSelected(updated);
      setHistoryCursors([]);
      setDecision(updated.status);
      setNote("");
      refreshDashboard();
      setMessage("Review decision and audit entry saved. No registration was changed.");
    } catch (requestError) {
      if (request.signal.aborted) return;
      if (requestError instanceof IrisEnrollmentError && [404, 409].includes(requestError.status ?? 0)) {
        try {
          const latest = await reloadConflictingAlert(accessToken, selected.id, request.signal);
          if (request.signal.aborted) return;
          setSelected(latest);
          setHistoryCursors([]);
          if (latest) setDecision(latest.status);
          refreshDashboard();
          setError(!latest ? "This alert is no longer available. The queue was refreshed."
            : latest.superseded_at ? "This comparison was superseded. Open the current alert to review the new evidence."
              : "This alert changed. Check the refreshed evidence before submitting your note again.");
        } catch (reloadError) {
          if (request.signal.aborted) return;
          setSelected(null);
          handleRequestError(reloadError, "Could not reload the alert.");
        }
      } else {
        handleRequestError(requestError, "Review decision could not be saved.");
      }
    } finally {
      if (requests.finish("mutation", request)) setIsLoading(false);
    }
  }

  async function retryMatching(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await loadMatching(true);
  }

  async function loadMatching(retry: boolean) {
    const id = Number(enrollmentId);
    if (!Number.isSafeInteger(id) || id < 1 || isLoading) return;
    const request = requests.start("mutation", true);
    if (!request) return;
    if (retry) {
      requests.cancel("detail");
      setIsDetailLoading(false);
      setSelected(null);
    }
    setIsLoading(true);
    setError("");
    setMatchMessage("");
    try {
      const result = retry ? await runIrisMatching(accessToken, id, request.signal)
        : await getIrisMatchingStatus(accessToken, id, request.signal);
      if (request.signal.aborted) return;
      if (retry) refreshDashboard();
      if (result.matching_status === "MATCHING_FAILED") {
        setError(result.matching_failure_code === "GALLERY_LIMIT"
          ? "Matching could not complete because the local gallery exceeds its limit."
          : "Matching could not be completed for this enrollment. Check the enrollment and retry if appropriate.");
        return;
      }
      setMatchMessage(`${formatStatus(result.matching_status)}. ${result.comparison_count} template comparison(s); ${result.potential_match_count} potential candidate registration(s).`);
    } catch (requestError) {
      if (!request.signal.aborted) handleRequestError(requestError, "Matching could not be run.");
    } finally {
      if (requests.finish("mutation", request)) setIsLoading(false);
    }
  }

  const registrationsAreEmpty = summary !== null
    && summary.total_registrations === 0
    && summary.total_iris_enrollments === 0
    && summary.total_duplicate_alerts === 0;
  const canReview = officer.role === "ADMIN" || officer.role === "REVIEWER";

  return (
    <>
      {error && <p className="form-message error" role="alert">{error}</p>}
      {message && <p className="form-message success" role="status">{message}</p>}

      {overview.pending && <p role="status">Loading overview…</p>}
      {overview.error && <p role="alert">{overview.error.message} <Button type="button" onClick={overview.reload}>Reload overview</Button></p>}
      {accessToken && summary && (
        <section className="dashboard-summary" aria-labelledby="summary-title" aria-busy={isLoading}>
          <div className="dashboard-section-heading">
            <div>
              <p className="eyebrow">Live database totals</p>
              <h2 id="summary-title">Investigation overview</h2>
            </div>
            {isLoading && <span role="status">Refreshing records…</span>}
          </div>
          <div className="dashboard-summary-grid">
            {summaryCards(summary).map((card) => (
              <article className="dashboard-summary-card" key={card.label}>
                <span>{card.label}</span>
                <strong>{card.value.toLocaleString()}</strong>
              </article>
            ))}
          </div>
          {registrationsAreEmpty && (
            <p className="dashboard-empty" role="status">
              No registrations, iris enrollments or duplicate alerts are stored yet.
            </p>
          )}
        </section>
      )}

      {accessToken && (
        <>
          {canReview && (
            <form className="review-matcher" onSubmit={(event) => void retryMatching(event)}>
              <label htmlFor="retry-enrollment-id">Authorized matching retry · enrollment ID
                <input
                  id="retry-enrollment-id"
                  type="number"
                  min="1"
                  value={enrollmentId}
                  onChange={(event) => setEnrollmentId(event.target.value)}
                  required
                />
              </label>
              <Button type="submit" disabled={isLoading || !enrollmentId}>
                {isLoading ? "Working…" : "Run matching retry"}
              </Button>
              <Button type="button" disabled={isLoading || !enrollmentId} onClick={() => void loadMatching(false)}>Check matching status</Button>
            </form>
          )}
          {matchMessage && <p className="form-message success" role="status">{matchMessage}</p>}

          <div className="review-layout officer-workspace" aria-busy={isLoading}>
            <section aria-labelledby="queue-title">
              <div className="dashboard-section-heading">
                <div>
                  <p className="eyebrow">Persisted alerts</p>
                  <h2 id="queue-title">Potential duplicate queue</h2>
                </div>
              </div>
              <div className="dashboard-filters">
                <label>Search alerts
                  <input value={search} maxLength={12} placeholder="IV-… / A-1 / E-1" disabled={isLoading}
                    onChange={e => changeQueue({ statusFilter, sortBy, cursors: [], search: e.target.value.toUpperCase().replace(/[^A-Z0-9-]/g, "") })} />
                </label>
                <label>Eye side
                  <select value={eye} disabled={isLoading} onChange={e => changeQueue({ statusFilter, sortBy, cursors: [], eye: e.target.value })}>
                    <option value="">Either eye</option><option value="left">Left</option><option value="right">Right</option>
                  </select>
                </label>
                <label htmlFor="alert-status-filter">Filter by status
                  <select
                    id="alert-status-filter"
                    value={statusFilter}
                    onChange={(event) => changeQueue({ statusFilter: event.target.value as StatusFilter, sortBy, cursors: [] })}
                    disabled={isLoading}
                  >
                    <option value="ALL">All statuses</option>
                    {REVIEW_STATUS_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>{formatStatus(option.value)}</option>
                    ))}
                  </select>
                </label>
                <label htmlFor="alert-sort">Sort alerts
                  <select
                    id="alert-sort"
                    value={sortBy}
                    onChange={(event) => changeQueue({ statusFilter, sortBy: event.target.value as AlertSort, cursors: [] })}
                    disabled={isLoading}
                  >
                    <option value="newest">Newest first</option>
                    <option value="lowest_distance">Lowest distance first (more similar; not confidence)</option>
                  </select>
                </label>
              </div>
              <label className="inline"><input type="checkbox" disabled={isLoading} checked={!currentOnly}
                onChange={e => changeQueue({ statusFilter, sortBy, cursors: [], currentOnly: !e.target.checked })} />
                Include superseded evidence</label>
              <small>Use A- for an alert number or E- for a query enrollment.</small>
              {queue.pending ? <p role="status">Loading alerts…</p> : queue.error ? (
                <p className="form-message error" role="alert">{queue.error.message} <Button type="button" onClick={() => { if (queue.error?.status === 409) changeQueue({ statusFilter, sortBy, cursors: [] }); else queue.reload(); }}>Reload alerts</Button></p>
              ) : alerts.length === 0 ? (
                <p className="dashboard-empty" role="status">
                  {statusFilter === "ALL"
                    ? "No persisted duplicate alerts are available for review."
                    : `No persisted alerts currently have status ${formatStatus(statusFilter)}.`}
                </p>
              ) : (
                <>
                  <p className="dashboard-result-count" role="status">{alerts.length} alert(s) in this view.</p>
                  <ul className="review-list">
                    {alerts.map((alert) => (
                      <li key={alert.id}>
                        <button
                          className={`review-alert${selected?.id === alert.id ? " selected" : ""}`}
                          type="button"
                          aria-pressed={selected?.id === alert.id}
                          disabled={isLoading}
                          onClick={() => void openAlert(alert.id)}
                        >
                          <strong>{alert.superseded_at ? "Superseded comparison" : "Potential duplicate — requires officer investigation"}</strong>
                          <span>Alert #{alert.id} · Enrollment #{alert.enrollment_id} · Registration #{alert.query_registration.id} ↔ #{alert.candidate_registration_id}</span>
                          <span>
                            {alert.query_registration.synthetic_voter_id} ↔ {alert.candidate_registration.synthetic_voter_id}
                          </span>
                          <span>
                            Normalized Hamming distance {alert.score.toFixed(4)} · threshold {alert.threshold.toFixed(4)} · {alert.eye_side} eye · <span className="badge">{formatStatus(alert.status)}</span>
                          </span>
                          <span>Created {formatDate(alert.created_at)}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {!queue.pending && !queue.error && <PageControls label="Alert pages" cursors={cursors} next={isLoading ? undefined : nextAlert}
                onChange={(next) => { if (!isLoading) changeQueue({ statusFilter, sortBy, cursors: next }); }} />}
            </section>

            <section className="review-detail" aria-labelledby="detail-title">
              <h2 id="detail-title">Alert details and record comparison</h2>
              {isDetailLoading && <p role="status">Loading alert details…</p>}
              {!selected && !isDetailLoading && (
                <p>Select an alert to compare its synthetic registration references and review the actual match metadata.</p>
              )}
              {selected && (
                <>
                  <p>
                    <strong>Potential duplicate — requires officer investigation</strong><br />
                    Alert #{selected.id} · {formatStatus(selected.status)} · created {formatDate(selected.created_at)}
                  </p>
                  <div className="dashboard-comparison">
                    {[
                      {
                        title: "Query registration",
                        registration: selected.query_registration,
                        enrollment: selected.query_enrollment,
                      },
                      {
                        title: "Potential candidate",
                        registration: selected.candidate_registration,
                        enrollment: selected.candidate_enrollment,
                      },
                    ].map(({ title, registration, enrollment }) => (
                      <section className="dashboard-record" key={title} aria-label={title}>
                        <h3>{title}</h3>
                        <dl>
                          <div><dt>Registration reference</dt><dd>#{registration.id}</dd></div>
                          <div><dt>Synthetic voter ID</dt><dd>{registration.synthetic_voter_id}</dd></div>
                          <div><dt>Name</dt><dd>{registration.full_name}</dd></div>
                          <div><dt>Registration status</dt><dd>{registration.status}</dd></div>
                          <div><dt>Registration created</dt><dd>{formatDate(registration.created_at)}</dd></div>
                          <div><dt>Iris enrollment</dt><dd>#{enrollment.id} · {enrollment.eye_side} eye</dd></div>
                          <div><dt>Image processing status</dt><dd>{enrollment.processing_status}</dd></div>
                          <div><dt>Matching status</dt><dd>{formatStatus(enrollment.matching_status)}</dd></div>
                          <div><dt>Enrollment created</dt><dd>{formatDate(enrollment.created_at)}</dd></div>
                        </dl>
                      </section>
                    ))}
                  </div>

                  <div className="dashboard-match-metadata">
                    <h3>Recorded comparison</h3>
                    <dl>
                      <div><dt>Normalized Hamming distance</dt><dd>{selected.score.toFixed(4)}</dd></div>
                      <div><dt>Threshold used</dt><dd>{selected.threshold.toFixed(4)}</dd></div>
                      <div><dt>Valid bits</dt><dd>{selected.valid_bits.toLocaleString()}</dd></div>
                      <div><dt>Match recorded</dt><dd>{formatDate(selected.created_at)}</dd></div>
                      <div><dt>Angular shift</dt><dd>{selected.angular_shift}</dd></div>
                      <div><dt>Matching algorithm/version</dt><dd>{selected.algorithm_version}</dd></div>
                      <div><dt>Template format version</dt><dd>{selected.template_format_version}</dd></div>
                    </dl>
                    <p>Lower distance indicates greater similarity. Only an officer can decide whether to investigate further.</p>
                  </div>

                  {selected.superseded_at ? (
                    <p className="dashboard-empty">This comparison was superseded. Its prior decisions remain in the history below.</p>
                  ) : canReview ? (
                    <form className="dashboard-review-form" onSubmit={(event) => void saveReview(event)}>
                      <h3>Record investigation action</h3>
                      <label htmlFor="review-status">Review action
                        <select
                          id="review-status"
                          value={decision}
                          onChange={(event) => setDecision(event.target.value as ReviewStatus)}
                        >
                          {availableStatuses(selected.status).map((statusValue) => (
                            <option key={statusValue} value={statusValue}>
                              {REVIEW_STATUS_OPTIONS.find((option) => option.value === statusValue)?.label ?? statusValue}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label htmlFor="review-note">Decision note (at least {MIN_REVIEW_NOTE_LENGTH} characters)
                        <textarea
                          id="review-note"
                          value={note}
                          onChange={(event) => setNote(event.target.value)}
                          minLength={MIN_REVIEW_NOTE_LENGTH}
                          maxLength={2000}
                          required
                        />
                      </label>
                      <Button type="submit" disabled={isLoading || note.trim().length < MIN_REVIEW_NOTE_LENGTH}>
                        {actionLabel(decision, selected.status)}
                      </Button>
                      <small>Keep notes about the synthetic review. Changes are audited and leave the registration status intact.</small>
                    </form>
                  ) : (
                    <p className="dashboard-empty" role="status">
                      This VIEWER account has read-only access. Review decisions require a REVIEWER or ADMIN role.
                    </p>
                  )}

                  <div className="review-history" aria-labelledby="audit-title">
                    <h3 id="audit-title">Review history</h3>
                    {alertHistory.pending ? <p role="status">Loading review history…</p> : alertHistory.error ? (
                      <p role="alert">{alertHistory.error.message} <Button type="button" onClick={alertHistory.reload}>Reload review history</Button></p>
                    ) : reviewHistory.length === 0 ? (
                      <p>No review actions recorded yet.</p>
                    ) : (
                      <ol>
                        {reviewHistory.map((event) => (
                          <li key={event.id}>
                            <strong>Decision: {formatStatus(event.decision)}</strong>
                            <span>{formatStatus(event.previous_status)} → {formatStatus(event.new_status)}</span>
                            <span>
                              {event.reviewer_name ?? event.reviewer_id} · {formatDate(event.created_at)}
                            </span>
                            <p>{event.note}</p>
                          </li>
                        ))}
                      </ol>
                    )}
                    {!alertHistory.pending && !alertHistory.error && <PageControls label="Review history pages"
                      cursors={historyCursors} next={(historyRows?.length ?? 0) > REVIEW_HISTORY_PAGE_SIZE ? reviewHistory[0]?.id : undefined}
                      onChange={setHistoryCursors} />}
                  </div>
                </>
              )}
            </section>
          </div>
        </>
      )}
      {officer.role === "ADMIN" && (
        <>

          <BiometricDataDeletion
            token={accessToken}
            view={view}
            onUnauthorized={onUnauthorized}
            onDeleted={(deletion: BiometricDeletionEvent) => {
              const deletedEnrollmentId = deletion.enrollment_reference;
              if (
                selected
                && (
                  selected.enrollment_id === deletedEnrollmentId
                  || selected.candidate_enrollment_id === deletedEnrollmentId
                )
              ) {
                setSelected(null);
              }
              requests.cancel("detail");
              setIsDetailLoading(false);
              refreshDashboard();
            }}
          />
        </>
      )}
    </>
  );
}

export default function DuplicateReview() {
  return (
    <main className="registration-shell officer-dashboard">
      <header className="registration-heading">
        <p className="eyebrow">Human review</p>
        <h1>Duplicate investigation</h1>
        <p>
          Review persisted potential duplicate alerts and their source records.
          A biometric similarity signal is not proof of identity or fraud and
          never automatically changes a registration.
        </p>
      </header>
      <OfficerAccess>{(session) => <DashboardWorkspace {...session} />}</OfficerAccess>
    </main>
  );
}
