import { createContext, useContext } from "react";
import type { OfficerLoginResponse } from "./api";

export type SessionContext = {
  session: OfficerLoginResponse | null;
  message: string;
  signIn: (username: string, password: string, signal: AbortSignal) => Promise<void>;
  signOut: () => Promise<void>;
  expire: (token: string) => void;
  view: Map<string, unknown>;
  signingOut: boolean;
};

export const OfficerSession = createContext<SessionContext | null>(null);

export function useOfficerSession() {
  const context = useContext(OfficerSession);
  if (!context) throw new Error("Officer session provider is missing.");
  return context;
}
