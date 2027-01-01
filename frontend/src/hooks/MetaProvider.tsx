import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, isAbortError, toApiError, type ApiError } from "../lib/api";
import type { MetaOut } from "../lib/types";
import { retryWhileWaking } from "../lib/wake";
import { MetaContext, type MetaState } from "./metaContext";

/** After this long without an answer we tell the visitor the server is waking up. */
const SLOW_AFTER_MS = 3000;
interface LoadState {
  meta: MetaOut | null;
  error: ApiError | null;
  wakingUp: boolean;
}

export function MetaProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<LoadState>({ meta: null, error: null, wakingUp: false });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const slowTimer = window.setTimeout(() => {
      setState((current) => (current.meta ? current : { ...current, wakingUp: true }));
    }, SLOW_AFTER_MS);

    const load = async () => {
      try {
        const meta = await retryWhileWaking(
          () => api.meta(controller.signal),
          controller.signal,
          () => setState((current) => ({ ...current, wakingUp: true })),
        );
        setState({ meta, error: null, wakingUp: false });
      } catch (caught) {
        if (controller.signal.aborted || isAbortError(caught)) return;
        setState({ meta: null, error: toApiError(caught), wakingUp: false });
      }
    };
    void load().finally(() => window.clearTimeout(slowTimer));

    return () => {
      controller.abort();
      window.clearTimeout(slowTimer);
    };
  }, [attempt]);

  const retry = useCallback(() => {
    setState({ meta: null, error: null, wakingUp: false });
    setAttempt((value) => value + 1);
  }, []);

  const value = useMemo<MetaState>(() => ({ ...state, retry }), [state, retry]);

  return <MetaContext.Provider value={value}>{children}</MetaContext.Provider>;
}
