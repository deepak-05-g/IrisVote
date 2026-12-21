import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";

import { Button } from "./ui/button";
import { IrisEnrollmentError, loginOfficer, logoutOfficer } from "../lib/api";
import type { OfficerLoginResponse } from "../lib/api";
import { useRequestScope } from "../lib/workflow";

export type OfficerWorkspaceSession = OfficerLoginResponse & {
  onUnauthorized: () => void;
  view: Map<string, unknown>;
};

type SessionContext = {
  session: OfficerLoginResponse | null;
  message: string;
  signIn: (username: string, password: string, signal: AbortSignal) => Promise<void>;
  signOut: () => Promise<void>;
  expire: (token: string) => void;
  view: Map<string, unknown>;
  signingOut: boolean;
};

const OfficerSession = createContext<SessionContext | null>(null);

function useOfficerSession() {
  const context = useContext(OfficerSession);
  if (!context) throw new Error("Officer session provider is missing.");
  return context;
}

export function OfficerSessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<OfficerLoginResponse | null>(null);
  const [message, setMessage] = useState("");
  const [view, setView] = useState(() => new Map<string, unknown>());
  const [signingOut, setSigningOut] = useState(false);
  const currentSession = useRef<OfficerLoginResponse | null>(null);
  const loginAttempt = useRef(0);

  function updateSession(value: OfficerLoginResponse | null) {
    currentSession.current = value;
    setView(new Map());
    setSession(value);
  }

  const expire = useCallback((token: string) => {
    if (currentSession.current?.access_token !== token) return;
    loginAttempt.current += 1;
    updateSession(null);
    setMessage("Your officer session expired or was revoked. Please sign in again.");
  }, []);

  useEffect(() => {
    if (!session) return;
    const remaining = Date.parse(session.expires_at) - Date.now();
    const timer = window.setTimeout(() => expire(session.access_token), Math.max(0, remaining));
    return () => window.clearTimeout(timer);
  }, [expire, session]);

  async function signIn(username: string, password: string, signal: AbortSignal) {
    const attempt = ++loginAttempt.current;
    setMessage("");
    const nextSession = await loginOfficer(username, password, signal);
    if (!signal.aborted && loginAttempt.current === attempt) updateSession(nextSession);
  }

  async function signOut() {
    const token = currentSession.current?.access_token;
    if (!token) return;
    loginAttempt.current += 1;
    updateSession(null);
    setSigningOut(true);
    setMessage("");
    try {
      await logoutOfficer(token);
    } catch (error) {
      if (!currentSession.current && !(error instanceof IrisEnrollmentError && error.status === 401)) {
        setMessage("Signed out on this device. Server revocation could not be confirmed.");
      }
    } finally { setSigningOut(false); }
  }

  return (
    <OfficerSession.Provider value={{ session, message, signIn, signOut, expire, view, signingOut }}>
      {children}
    </OfficerSession.Provider>
  );
}

function OfficerSignIn({ signIn }: Pick<SessionContext, "signIn">) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const requests = useRequestScope();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!username.trim() || !password || pending) return;
    const request = requests.start("login", true);
    if (!request) return;
    setPending(true);
    setError("");
    try {
      await signIn(username.trim(), password, request.signal);
    } catch (requestError) {
      if (!request.signal.aborted) setError(requestError instanceof IrisEnrollmentError ? requestError.message : "Sign in could not be completed.");
    } finally {
      if (requests.finish("login", request)) {
        setPassword("");
        setPending(false);
      }
    }
  }

  return (
    <form className="officer-login-form" onSubmit={submit}>
      <p className="eyebrow">Officer sign in</p>
      <label>Username or email
        <input autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} maxLength={120} required />
      </label>
      <label>Password
        <input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} maxLength={128} required />
      </label>
      <Button type="submit" disabled={pending || !username.trim() || !password}>{pending ? "Signing in…" : "Sign in"}</Button>
      <small>The officer session is held in memory. Reloading signs you out.</small>
      {error && <p className="form-message error" role="alert">{error}</p>}
    </form>
  );
}

export function OfficerAccess({ intake = false, children }: {
  intake?: boolean;
  children: (session: OfficerWorkspaceSession) => ReactNode;
}) {
  const { session, signIn, signOut, expire, message, view, signingOut } = useOfficerSession();
  const accessToken = session?.access_token;
  const onUnauthorized = useCallback(() => {
    if (accessToken) expire(accessToken);
  }, [accessToken, expire]);

  if (!session) return (
    <>
      {message && <p className="form-message warning" role="status">{message}</p>}
      {signingOut ? <p role="status">Signing out…</p> : <OfficerSignIn signIn={signIn} />}
    </>
  );

  const canEnter = !intake || session.officer.role === "ADMIN" || session.officer.role === "REVIEWER";
  return (
    <>
      <div className="officer-session">
        <p>Signed in as <strong>{session.officer.full_name}</strong> · {session.officer.role}</p>
        <Button type="button" onClick={() => void signOut()}>Sign out</Button>
      </div>
      {canEnter ? (
        <div key={accessToken}>{children({ ...session, onUnauthorized, view })}</div>
      ) : (
        <p className="form-message warning" role="status">Registration and iris enrollment require an ADMIN or REVIEWER account.</p>
      )}
    </>
  );
}
