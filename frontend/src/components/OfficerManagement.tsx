import { useState } from "react";
import type { FormEvent } from "react";

import PageControls from "./PageControls";
import { useRead, useRequestScope, useSessionView } from "../lib/workflow";
import { Button } from "./ui/button";
import {
  createOfficer,
  IrisEnrollmentError,
  listOfficerAuditEvents,
  listOfficers,
  updateOfficer,
  type Officer,
  type OfficerAuditEvent,
  type OfficerRole,
} from "../lib/api";

type Props = {
  token: string;
  view: Map<string, unknown>;
  currentOfficer: Officer;
  onUnauthorized: () => void;
};

const ROLE_OPTIONS: OfficerRole[] = ["ADMIN", "REVIEWER", "VIEWER"];

function messageFrom(error: unknown): string {
  return error instanceof IrisEnrollmentError ? error.message : "Officer management request failed.";
}

function formatDate(value: string): string {
  return new Date(value).toLocaleString();
}

function describeEvent(event: OfficerAuditEvent): string {
  if (event.action === "ROLE_CHANGED") {
    return `Role changed from ${event.previous_role} to ${event.new_role}`;
  }
  if (event.action === "ACTIVATED" || event.action === "DEACTIVATED") {
    return `Account ${event.action.toLowerCase()}`;
  }
  if (event.action === "BOOTSTRAP_ADMIN_CREATED") return "Initial administrator created";
  return `Officer account created with role ${event.new_role}`;
}

export default function OfficerManagement({ token, currentOfficer, onUnauthorized, view }: Props) {
  const [editedRoles, setEditedRoles] = useState<Record<string, OfficerRole>>({});
  const [fullName, setFullName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<OfficerRole>("REVIEWER");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const requests = useRequestScope();
  const accounts = useRead("accounts", (signal) => listOfficers(token, signal), onUnauthorized);
  const officers = accounts.data ?? [];
  const [cursors, setCursors] = useSessionView(view, "officer-audit", [] as number[]);
  const audit = useRead(JSON.stringify(cursors), (signal) =>
    listOfficerAuditEvents(token, { before: cursors.at(-1), limit: 21, signal }), onUnauthorized);
  const events = audit.data?.slice(0, 20) ?? [];

  async function runManagementAction(action: (signal: AbortSignal) => Promise<void>, fallback: string) {
    const request = requests.start("officer", true);
    if (!request) return;
    setIsLoading(true);
    setError("");
    setMessage("");
    try {
      await action(request.signal);
      if (request.signal.aborted) return;
      setEditedRoles({});
      accounts.reload();
      audit.reload();
    } catch (requestError) {
      if (request.signal.aborted) return;
      if (requestError instanceof IrisEnrollmentError && requestError.status === 401) onUnauthorized();
      else {
        setError(messageFrom(requestError) || fallback);
        if (requestError instanceof IrisEnrollmentError && requestError.status === 409) {
          setEditedRoles({});
          accounts.reload();
          audit.reload();
        }
      }
    } finally {
      if (requests.finish("officer", request)) setIsLoading(false);
    }
  }

  async function submitNewOfficer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await runManagementAction(async (signal) => {
      const created = await createOfficer(token, {
        full_name: fullName,
        username,
        password,
        role,
      }, signal);
      if (signal.aborted) return;
      setPassword("");
      setFullName("");
      setUsername("");
      setMessage(`Created ${created.full_name} as ${created.role}.`);
    }, "Officer account could not be created.");
  }

  async function saveRole(officer: Officer) {
    const nextRole = editedRoles[officer.id] ?? officer.role;
    if (nextRole === officer.role) return;
    if (!window.confirm(`Change ${officer.full_name}'s role from ${officer.role} to ${nextRole}?`)) {
      return;
    }
    await runManagementAction(async (signal) => {
      await updateOfficer(token, officer.id, { role: nextRole, expected_revision: officer.revision }, signal);
      if (signal.aborted) return;
      setMessage(`Updated ${officer.full_name}'s role.`);
    }, "Officer role could not be updated.");
  }

  async function toggleActive(officer: Officer) {
    const nextActive = !officer.is_active;
    const action = nextActive ? "activate" : "deactivate";
    if (!window.confirm(`${action[0].toUpperCase()}${action.slice(1)} ${officer.full_name}'s account?`)) {
      return;
    }
    await runManagementAction(async (signal) => {
      await updateOfficer(token, officer.id, { is_active: nextActive, expected_revision: officer.revision }, signal);
      if (signal.aborted) return;
      setMessage(`${officer.full_name}'s account was ${nextActive ? "activated" : "deactivated"}.`);
    }, `Officer account could not be ${action}d.`);
  }

  return (
    <section className="officer-management" aria-labelledby="officer-management-title">
      <div className="dashboard-section-heading">
        <div>
          <p className="eyebrow">Administrator only</p>
          <h2 id="officer-management-title">Officer accounts</h2>
        </div>
      </div>
      <p className="officer-management-intro">
        Account creation, role changes and activation decisions are recorded in the audit history.
        Passwords and password hashes are never shown.
      </p>

      {error && <p className="form-message error" role="alert">{error}</p>}
      {message && <p className="form-message success" role="status">{message}</p>}

      <form className="officer-create-form" onSubmit={(event) => void submitNewOfficer(event)}>
        <h3>Create officer</h3>
        <label htmlFor="officer-name">Full name
          <input
            id="officer-name"
            autoComplete="name"
            value={fullName}
            onChange={(event) => setFullName(event.target.value)}
            maxLength={120}
            required
          />
        </label>
        <label htmlFor="officer-username">Username or email
          <input
            id="officer-username"
            autoComplete="off"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            minLength={3}
            maxLength={120}
            required
          />
        </label>
        <label htmlFor="officer-password">Initial password (12–128 characters)
          <input
            id="officer-password"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            minLength={12}
            maxLength={128}
            required
          />
        </label>
        <label htmlFor="officer-role">Role
          <select
            id="officer-role"
            value={role}
            onChange={(event) => setRole(event.target.value as OfficerRole)}
          >
            {ROLE_OPTIONS.map((option) => <option key={option} value={option}>{option}</option>)}
          </select>
        </label>
        <Button type="submit" disabled={isLoading}>
          {isLoading ? "Saving…" : "Create officer"}
        </Button>
      </form>

      <div className="officer-account-list" aria-busy={isLoading}>
        <h3>Existing accounts</h3>
        {accounts.error ? <p role="alert">{accounts.error.message} <Button type="button" onClick={accounts.reload}>Reload accounts</Button></p> : accounts.pending ? (
          <p role="status">Loading officer accounts…</p>
        ) : officers.length === 0 ? (
          <p className="dashboard-empty" role="status">No officer accounts are available.</p>
        ) : (
          <ul>
            {officers.map((officer) => (
              <li key={officer.id}>
                <div className="officer-account-identity">
                  <strong>{officer.full_name}</strong>
                  <span>{officer.username} · {officer.is_active ? "Active" : "Inactive"}</span>
                  <small>{officer.id}</small>
                </div>
                <label htmlFor={`officer-role-${officer.id}`}>Role
                  <select
                    id={`officer-role-${officer.id}`}
                    value={editedRoles[officer.id] ?? officer.role}
                    onChange={(event) => setEditedRoles((current) => ({
                      ...current,
                      [officer.id]: event.target.value as OfficerRole,
                    }))}
                    disabled={isLoading || officer.id === currentOfficer.id}
                  >
                    {ROLE_OPTIONS.map((option) => <option key={option} value={option}>{option}</option>)}
                  </select>
                </label>
                <Button
                  type="button"
                  disabled={isLoading || officer.id === currentOfficer.id || (editedRoles[officer.id] ?? officer.role) === officer.role}
                  onClick={() => void saveRole(officer)}
                >
                  Save role
                </Button>
                <Button
                  type="button"
                  disabled={isLoading || officer.id === currentOfficer.id}
                  onClick={() => void toggleActive(officer)}
                >
                  {officer.is_active ? "Deactivate" : "Activate"}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="officer-audit-list">
        <h3>Account audit history</h3>
        {audit.error ? <p role="alert">{audit.error.message} <Button type="button" onClick={audit.reload}>Reload account history</Button></p> : audit.pending ? <p role="status">Loading account history…</p> : events.length === 0 ? (
          <p className="dashboard-empty" role="status">No account changes have been recorded.</p>
        ) : (
          <ol>
            {events.map((event) => (
              <li key={event.id}>
                <strong>{describeEvent(event)}</strong>
                <span>Actor {event.actor_officer_id ?? "initial setup"} · target {event.target_officer_id}</span>
                <time dateTime={event.created_at}>{formatDate(event.created_at)}</time>
              </li>
            ))}
          </ol>
        )}
        {!audit.pending && !audit.error && <PageControls label="Account audit pages" cursors={cursors}
          next={(audit.data?.length ?? 0) > 20 ? events.at(-1)?.id : undefined} onChange={setCursors} />}
      </div>
    </section>
  );
}
