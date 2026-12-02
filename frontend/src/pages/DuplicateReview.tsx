import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";

import { Button } from "../components/ui/button";
import BiometricDataDeletion from "../components/BiometricDataDeletion";
import OfficerManagement from "../components/OfficerManagement";
import {
  IrisEnrollmentError,
  loginOfficer,
  logoutOfficer,
  getDuplicateAlert,
  getOfficerDashboardSummary,
  listDuplicateAlerts,
  REVIEW_STATUS_OPTIONS,
  REVIEW_STATUS_TRANSITIONS,
  runIrisMatching,
  updateDuplicateAlert,
  type AlertSort,
  type BiometricDeletionEvent,
  type DuplicateAlert,
  type DuplicateAlertDetail,
  type Officer,
  type OfficerDashboardSummary,
  type ReviewStatus,
} from "../lib/api";

type StatusFilter = ReviewStatus | "ALL";
const MIN_REVIEW_NOTE_LENGTH = 10;
const ALERT_PAGE_SIZE = 100;

function getErrorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

function formatStatus(status: string): string {
  if (status === "CONFIRMED_POTENTIAL_DUPLICATE") {
    return "Confirmed potential duplicate — further investigation required";
  }
  return status.replaceAll("_", " ").toLowerCase().replace(/^./, (letter) => letter.toUpperCase());
}

function formatDate(value: string): string {
  return new Date(value).toLocaleString();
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

export default function DuplicateReview() {
  const [loginUsername, setLoginUsername] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [accessToken, setAccessToken] = useState("");
  const [accessTokenExpiresAt, setAccessTokenExpiresAt] = useState("");
  const [officer, setOfficer] = useState<Officer | null>(null);
  const [summary, setSummary] = useState<OfficerDashboardSummary | null>(null);
  const [alerts, setAlerts] = useState<DuplicateAlert[]>([]);
  const [hasMoreAlerts, setHasMoreAlerts] = useState(false);
  const [selected, setSelected] = useState<DuplicateAlertDetail | null>(null);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL");
  const [sortBy, setSortBy] = useState<AlertSort>("newest");
  const [decision, setDecision] = useState<ReviewStatus>("UNDER_REVIEW");
  const [note, setNote] = useState("");
  const [enrollmentId, setEnrollmentId] = useState("");
  const [matchMessage, setMatchMessage] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [isDetailLoading, setIsDetailLoading] = useState(false);

  const expireSession = useCallback(() => {
    setAccessToken("");
    setAccessTokenExpiresAt("");
    setOfficer(null);
    setSummary(null);
    setAlerts([]);
    setHasMoreAlerts(false);
    setSelected(null);
    setNote("");
    setError("");
    setMessage("");
    setMatchMessage("");
  }, []);

  const handleRequestError = useCallback((requestError: unknown, fallback: string) => {
    if (requestError instanceof IrisEnrollmentError && requestError.status === 401) {
      expireSession();
      setError("Your officer session expired or was revoked. Please sign in again.");
    } else {
      setError(getErrorMessage(requestError, fallback));
    }
  }, [expireSession]);

  const handleUnauthorized = useCallback(() => {
    expireSession();
    setError("Your officer session expired or was revoked. Please sign in again.");
  }, [expireSession]);

  useEffect(() => {
    if (!accessToken || !accessTokenExpiresAt) return undefined;
    const expiresIn = new Date(accessTokenExpiresAt).getTime() - Date.now();
    const timeout = window.setTimeout(handleUnauthorized, Math.max(0, expiresIn));
    return () => window.clearTimeout(timeout);
  }, [accessToken, accessTokenExpiresAt, handleUnauthorized]);

  async function loadDashboard(
    token: string,
    filter: StatusFilter,
    sort: AlertSort,
  ): Promise<boolean> {
    setIsLoading(true);
    setError("");
    try {
      const selectedStatus = filter === "ALL" ? undefined : filter;
      const [nextSummary, nextAlerts] = await Promise.all([
        getOfficerDashboardSummary(token),
        listDuplicateAlerts(token, selectedStatus, sort, ALERT_PAGE_SIZE),
      ]);
      setSummary(nextSummary);
      setAlerts(nextAlerts);
      setHasMoreAlerts(nextAlerts.length === ALERT_PAGE_SIZE);
      return true;
    } catch (requestError) {
      handleRequestError(requestError, "The officer dashboard could not be loaded.");
      return false;
    } finally {
      setIsLoading(false);
    }
  }

  async function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!loginUsername.trim() || !loginPassword) return;
    setIsLoading(true);
    setMessage("");
    setError("");
    try {
      const session = await loginOfficer(loginUsername.trim(), loginPassword);
      if (await loadDashboard(session.access_token, statusFilter, sortBy)) {
        setAccessToken(session.access_token);
        setAccessTokenExpiresAt(session.expires_at);
        setOfficer(session.officer);
        setLoginPassword("");
        setMessage(`Welcome, ${session.officer.full_name}. Dashboard records are current.`);
      }
    } catch (requestError) {
      setError(getErrorMessage(requestError, "Sign in could not be completed."));
    } finally {
      setIsLoading(false);
    }
  }

  async function openAlert(alertId: number) {
    if (!accessToken) return;
    setIsDetailLoading(true);
    setError("");
    setMessage("");
    try {
      const detail = await getDuplicateAlert(accessToken, alertId);
      setSelected(detail);
      setDecision(detail.status);
      setNote("");
    } catch (requestError) {
      handleRequestError(requestError, "Could not load alert details.");
    } finally {
      setIsDetailLoading(false);
    }
  }

  async function saveReview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || !accessToken || note.trim().length < MIN_REVIEW_NOTE_LENGTH) return;
    if (
      decision !== selected.status
      && !window.confirm(
        `Record "${formatStatus(decision)}" for alert #${selected.id}? ` +
        "This decision will be audited and will not change the registration.",
      )
    ) {
      return;
    }

    setIsLoading(true);
    setError("");
    setMessage("");
    try {
      const updated = await updateDuplicateAlert(
        accessToken,
        selected.id,
        decision,
        note.trim(),
        selected.status,
      );
      setSelected(updated);
      setNote("");
      await loadDashboard(accessToken, statusFilter, sortBy);
      setMessage("Review decision and audit entry saved. No registration was changed.");
    } catch (requestError) {
      handleRequestError(requestError, "Review decision could not be saved.");
    } finally {
      setIsLoading(false);
    }
  }

  async function retryMatching(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const id = Number(enrollmentId);
    if (!accessToken || !Number.isInteger(id) || id < 1) return;
    setIsLoading(true);
    setError("");
    setMatchMessage("");
    try {
      const result = await runIrisMatching(accessToken, id);
      setMatchMessage(
        `${result.matching_status}: ${result.comparison_count} template comparison(s); ` +
        `${result.potential_match_count} potential candidate registration(s).`,
      );
      await loadDashboard(accessToken, statusFilter, sortBy);
    } catch (requestError) {
      handleRequestError(requestError, "Matching could not be run.");
    } finally {
      setIsLoading(false);
    }
  }

  async function loadMoreAlerts() {
    if (!accessToken || isLoading) return;
    setIsLoading(true);
    setError("");
    try {
      const selectedStatus = statusFilter === "ALL" ? undefined : statusFilter;
      const nextAlerts = await listDuplicateAlerts(
        accessToken,
        selectedStatus,
        sortBy,
        ALERT_PAGE_SIZE,
        alerts.length,
      );
      setAlerts((current) => [...current, ...nextAlerts]);
      setHasMoreAlerts(nextAlerts.length === ALERT_PAGE_SIZE);
    } catch (requestError) {
      handleRequestError(requestError, "More alerts could not be loaded.");
    } finally {
      setIsLoading(false);
    }
  }

  async function changeStatusFilter(value: StatusFilter) {
    setStatusFilter(value);
    if (accessToken) await loadDashboard(accessToken, value, sortBy);
  }

  async function changeSort(value: AlertSort) {
    setSortBy(value);
    if (accessToken) await loadDashboard(accessToken, statusFilter, value);
  }

  async function disconnect() {
    let revocationFailed = false;
    try {
      await logoutOfficer(accessToken);
    } catch {
      revocationFailed = true;
    } finally {
      expireSession();
    }
    if (revocationFailed) {
      setError("Signed out on this device, but server revocation could not be confirmed. The token expires shortly.");
    } else {
      setMessage("Signed out and revoked the access token.");
    }
  }

  const registrationsAreEmpty = summary !== null
    && summary.total_registrations === 0
    && summary.total_iris_enrollments === 0
    && summary.total_duplicate_alerts === 0;
  const canReview = officer?.role === "ADMIN" || officer?.role === "REVIEWER";

  return (
    <main className="registration-shell officer-dashboard">
      <a className="back-link" href="/">← Back to IrisVote</a>
      <header className="registration-heading">
        <p className="eyebrow">Stage 6 · Secure officer workspace</p>
        <h1>Officer investigation dashboard.</h1>
        <p>
          Review persisted potential duplicate alerts and their source records.
          A biometric similarity signal is not proof of identity or fraud and
          never automatically changes a registration.
        </p>
      </header>

      {officer && accessToken && (
        <div className="officer-session">
          <p>Signed in as <strong>{officer.full_name}</strong> · {officer.role}</p>
          <Button type="button" disabled={isLoading} onClick={() => void disconnect()}>
            Sign out
          </Button>
        </div>
      )}
      {!accessToken && (
        <form className="officer-login-form" onSubmit={(event) => void connect(event)}>
          <p className="eyebrow">Officer sign in</p>
          <label htmlFor="officer-login-username">Username or email
            <input
              id="officer-login-username"
              type="text"
              autoComplete="username"
              value={loginUsername}
              onChange={(event) => setLoginUsername(event.target.value)}
              maxLength={120}
              required
            />
          </label>
          <label htmlFor="officer-login-password">Password
            <input
              id="officer-login-password"
              type="password"
              autoComplete="current-password"
              value={loginPassword}
              onChange={(event) => setLoginPassword(event.target.value)}
              maxLength={128}
              required
            />
          </label>
          <Button type="submit" disabled={isLoading || !loginUsername.trim() || !loginPassword}>
            {isLoading ? "Signing in…" : "Sign in"}
          </Button>
          <small>Access tokens are short-lived and held in memory only. Reloading this page signs you out.</small>
        </form>
      )}

      {error && <p className="form-message error" role="alert">{error}</p>}
      {message && <p className="form-message success" role="status">{message}</p>}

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
                <label htmlFor="alert-status-filter">Filter by status
                  <select
                    id="alert-status-filter"
                    value={statusFilter}
                    onChange={(event) => void changeStatusFilter(event.target.value as StatusFilter)}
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
                    onChange={(event) => void changeSort(event.target.value as AlertSort)}
                    disabled={isLoading}
                  >
                    <option value="newest">Newest first</option>
                    <option value="lowest_distance">Lowest distance first (more similar; not confidence)</option>
                  </select>
                </label>
              </div>
              {alerts.length === 0 ? (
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
                          disabled={isLoading || isDetailLoading}
                          onClick={() => void openAlert(alert.id)}
                        >
                          <strong>Potential duplicate — requires officer investigation</strong>
                          <span>Alert #{alert.id} · Registration #{alert.query_registration.id} ↔ #{alert.candidate_registration_id}</span>
                          <span>
                            {alert.query_registration.synthetic_voter_id} ↔ {alert.candidate_registration.synthetic_voter_id}
                          </span>
                          <span>
                            Normalized Hamming distance {alert.score.toFixed(4)} · threshold {alert.threshold.toFixed(4)} · {alert.eye_side} eye · {formatStatus(alert.status)}
                          </span>
                          <span>Created {formatDate(alert.created_at)}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {hasMoreAlerts && (
                <Button type="button" disabled={isLoading} onClick={() => void loadMoreAlerts()}>
                  {isLoading ? "Loading…" : "Load more alerts"}
                </Button>
              )}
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
                      <div><dt>Normalized Hamming distance</dt><dd>{selected.score.toFixed(4)} ({(selected.score * 100).toFixed(2)}%)</dd></div>
                      <div><dt>Threshold used</dt><dd>{selected.threshold.toFixed(4)} ({(selected.threshold * 100).toFixed(2)}%)</dd></div>
                      <div><dt>Valid bits</dt><dd>{selected.valid_bits.toLocaleString()}</dd></div>
                      <div><dt>Angular shift</dt><dd>{selected.angular_shift}</dd></div>
                      <div><dt>Matching algorithm/version</dt><dd>{selected.algorithm_version}</dd></div>
                    </dl>
                    <p>Lower distance means more similar for this algorithm; it is not a confidence score or proof of identity.</p>
                  </div>

                  {canReview ? (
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
                      <small>Changes are audited. No review action changes a registration.</small>
                    </form>
                  ) : (
                    <p className="dashboard-empty" role="status">
                      This VIEWER account has read-only access. Review decisions require a REVIEWER or ADMIN role.
                    </p>
                  )}

                  <div className="review-history" aria-labelledby="audit-title">
                    <h3 id="audit-title">Review history</h3>
                    {selected.review_history.length === 0 ? (
                      <p>No review actions recorded yet.</p>
                    ) : (
                      <ol>
                        {selected.review_history.map((event) => (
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
                  </div>
                </>
              )}
            </section>
          </div>
        </>
      )}
      {accessToken && officer?.role === "ADMIN" && (
        <>
          <OfficerManagement
            token={accessToken}
            currentOfficer={officer}
            onUnauthorized={handleUnauthorized}
          />
          <BiometricDataDeletion
            token={accessToken}
            onUnauthorized={handleUnauthorized}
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
              void loadDashboard(accessToken, statusFilter, sortBy);
            }}
          />
        </>
      )}
    </main>
  );
}
