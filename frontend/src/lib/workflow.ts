import { useCallback, useEffect, useEffectEvent, useRef, useState } from "react";
import { IrisEnrollmentError } from "./api";

export function useRequestScope() {
  const requests = useRef(new Map<string, AbortController>());
  useEffect(() => {
    const active = requests.current;
    return () => {
      for (const request of active.values()) request.abort();
      active.clear();
    };
  }, []);
  const start = useCallback((key: string, exclusive = false) => {
    const existing = requests.current.get(key);
    if (existing && exclusive) return null;
    existing?.abort();
    const controller = new AbortController();
    requests.current.set(key, controller);
    return controller;
  }, []);
  const finish = useCallback((key: string, controller: AbortController) => {
    if (requests.current.get(key) === controller) requests.current.delete(key);
    return !controller.signal.aborted;
  }, []);
  const cancel = useCallback((key: string) => {
    requests.current.get(key)?.abort();
    requests.current.delete(key);
  }, []);
  return { start, finish, cancel };
}

export function useRead<T>(key: string | null, load: (signal: AbortSignal) => Promise<T>, unauthorized: () => void) {
  const [attempt, setAttempt] = useState({ key, generation: 0 });
  if (attempt.key !== key) setAttempt({ key, generation: attempt.generation + 1 });
  const generation = attempt.generation;
  const [result, setResult] = useState<{ key: string; generation: number; data?: T; error?: IrisEnrollmentError }>();
  const request = useEffectEvent(load);
  const expire = useEffectEvent(unauthorized);
  useEffect(() => {
    if (key === null) return;
    const controller = new AbortController();
    request(controller.signal).then((data) => {
      if (!controller.signal.aborted) setResult({ key, generation, data });
    }).catch((error: unknown) => {
      if (controller.signal.aborted) return;
      if (error instanceof IrisEnrollmentError && error.status === 401) expire();
      else setResult({
        key, generation,
        error: error instanceof IrisEnrollmentError ? error : new IrisEnrollmentError("Could not load these records."),
      });
    });
    return () => controller.abort();
  }, [key, generation]);
  const current = attempt.key === key && result?.key === key && result.generation === generation ? result : undefined;
  return { data: current?.data, error: current?.error, pending: key !== null && !current,
    reload: () => setAttempt((old) => ({ key: old.key, generation: old.generation + 1 })) };
}

export function useSessionView<T>(view: Map<string, unknown>, key: string, initial: T) {
  const [value, setValue] = useState(() => (view.get(key) as T | undefined) ?? initial);
  return [value, (next: T) => {
    view.set(key, next);
    setValue(next);
  }] as const;
}

