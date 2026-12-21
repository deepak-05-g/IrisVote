import { useState } from "react";
import type { FormEvent } from "react";

import LocalLink from "../components/LocalLink";
import { OfficerAccess } from "../components/OfficerAccess";
import type { OfficerWorkspaceSession } from "../components/OfficerAccess";
import { Button } from "../components/ui/button";
import { createRegistration, IrisEnrollmentError } from "../lib/api";
import { useRequestScope } from "../lib/workflow";

export function generateId() {
  const bytes = window.crypto.getRandomValues(new Uint8Array(3));
  return "IV-" + Array.from(bytes, (value) => value.toString(16).padStart(2, "0")).join("").toUpperCase();
}

function RegistrationForm({ access_token, onUnauthorized, view }: OfficerWorkspaceSession) {
  const [voterId, setVoterId] = useState(generateId);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const requests = useRequestScope();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSubmitting || success) return;
    const request = requests.start("registration", true);
    if (!request) return;
    setIsSubmitting(true);
    setError("");
    setSuccess("");
    try {
      const registration = await createRegistration(access_token, { synthetic_voter_id: voterId }, request.signal);
      if (request.signal.aborted) return;
      setSuccess(`Registration ${registration.synthetic_voter_id} was submitted for review.`);

    } catch (requestError) {
      if (request.signal.aborted) return;
      if (requestError instanceof IrisEnrollmentError && requestError.status === 401) {
        onUnauthorized();
      } else {
        setError(requestError instanceof Error ? requestError.message : "Registration could not be completed.");
      }
    } finally {
      if (requests.finish("registration", request)) setIsSubmitting(false);
    }
  }

  return (
    <form className="registration-form" onSubmit={submit}>
      <label>Fictional name<input readOnly value={`Synthetic ${voterId}`} /></label>
      <label>Example date of birth<input type="date" readOnly value="1990-01-01" /></label>
      <label className="full-width">Example address<textarea readOnly value="Fictional demonstration address" /></label>
      <label>Synthetic voter ID<input readOnly value={voterId} /></label>
      {error && <p className="form-message error" role="alert">{error}</p>}
      {success && <p className="form-message success" role="status">{success} <LocalLink href="/iris-enrollment" onClick={() => {
        view.set("registration-picker", { search: voterId, cursors: [], registrationId: "" });
      }}>Open iris enrollment</LocalLink></p>}
      <div className="form-actions">
        <Button type="submit" disabled={isSubmitting || !!success}>{isSubmitting ? "Submitting…" : "Submit for review"}</Button>
        <Button type="button" disabled={isSubmitting} onClick={() => { setVoterId(generateId()); setError(""); setSuccess(""); }}>Generate another ID</Button>
      </div>
    </form>
  );
}

export default function Register() {
  return (
    <main className="registration-shell">
      <LocalLink className="back-link" href="/">← Back to IrisVote</LocalLink>
      <div className="registration-heading">
        <p className="eyebrow">Registration intake</p>
        <h1>New synthetic registration</h1>
        <p>IrisVote generates the example details for this academic demonstration.</p>
      </div>
      <OfficerAccess intake>{(session) => <RegistrationForm {...session} />}</OfficerAccess>
    </main>
  );
}
