import { useEffect, useState } from "react";
import type { FormEvent } from "react";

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
  currentOfficer: Officer;
  onUnauthorized: () => void;
};

const ROLE_OPTIONS: OfficerRole[] = ["ADMIN", "REVIEWER", "VIEWER"];

function messageFrom(error: unknown): string {
  return error instanceof Error ? error.message : "Officer management request failed.";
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

export default function OfficerManagement({ token, currentOfficer, onUnauthorized }: Props) {
  const [officers, setOfficers] = useState<Officer[]>([]);
  const [events, setEvents] = useState<OfficerAuditEvent[]>([]);
  const [editedRoles, setEditedRoles] = useState<Record<string, OfficerRole>>({});
  const [fullName, setFullName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<OfficerRole>("REVIEWER");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function refreshAccounts() {
    const [nextOfficers, nextEvents] = await Promise.all([
      listOfficers(token),
      listOfficerAuditEvents(token),
    ]);
    setOfficers(nextOfficers);
    setEvents(nextEvents);
    setEditedRoles(
      Object.fromEntries(nextOfficers.map((officer) => [officer.id, officer.role])),
    );
  }

  useEffect(() => {
    let active = true;
    async function load() {
      setIsLoading(true);
      try {
        const [nextOfficers, nextEvents] = await Promise.all([
          listOfficers(token),
          listOfficerAuditEvents(token),
        ]);
        if (!active) return;
        setOfficers(nextOfficers);
        setEvents(nextEvents);
        setEditedRoles(
          Object.fromEntries(nextOfficers.map((officer) => [officer.id, officer.role])),
        );
      } catch (requestError) {
        if (!active) return;
        if (requestError instanceof IrisEnrollmentError && requestError.status === 401) {
          onUnauthorized();
        } else {
          setError(messageFrom(requestError));
        }
      } finally {
        if (active) setIsLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [token, onUnauthorized]);

  async function runManagementAction(action: () => Promise<void>, fallback: string) {
    setIsLoading(true);
    setError("");
    setMessage("");
    try {
      await action();
    } catch (requestError) {
      if (requestError instanceof IrisEnrollmentError && requestError.status === 401) {
        onUnauthorized();
      } else {
        setError(requestError instanceof Error ? requestError.message : fallback);
      }
    } finally {
      setIsLoading(false);
    }
  }

  async function submitNewOfficer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await runManagementAction(async () => {
      const created = await createOfficer(token, {
        full_name: fullName,
        username,
        password,
        role,
      });
      setPassword("");
      setFullName("");
      setUsername("");
      await refreshAccounts();
      setMessage(`Created ${created.full_name} as ${created.role}.`);
    }, "Officer account could not be created.");
  }

  async function saveRole(officer: Officer) {
    const nextRole = editedRoles[officer.id];
    if (nextRole === officer.role) return;
    if (!window.confirm(`Change ${officer.full_name}'s role from ${officer.role} to ${nextRole}?`)) {
      return;
    }
    await runManagementAction(async () => {
      await updateOfficer(token, officer.id, { role: nextRole });
      await refreshAccounts();
      setMessage(`Updated ${officer.full_name}'s role.`);
    }, "Officer role could not be updated.");
  }

  async function toggleActive(officer: Officer) {
    const nextActive = !officer.is_active;
    const action = nextActive ? "activate" : "deactivate";
    if (!window.confirm(`${action[0].toUpperCase()}${action.slice(1)} ${officer.full_name}'s account?`)) {
      return;
    }
    await runManagementAction(async () => {
      await updateOfficer(token, officer.id, { is_active: nextActive });
      await refreshAccounts();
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
        {isLoading && officers.length === 0 ? (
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
                  disabled={isLoading || officer.id === currentOfficer.id || editedRoles[officer.id] === officer.role}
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
        {events.length === 0 ? (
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
      </div>
    </section>
  );
}
