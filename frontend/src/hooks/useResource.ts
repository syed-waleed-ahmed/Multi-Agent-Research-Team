import { useCallback, useEffect, useState } from "react";
import { isAbortError, toApiError, type ApiError } from "../lib/api";
import { retryWhileWaking } from "../lib/wake";

export interface Resource<T> {
  /** What was loaded last; it stays while newer data is on its way. */
  data: T | null;
  /** Why the last attempt failed; cleared by the next success. */
  error: ApiError | null;
  loading: boolean;
  refresh: () => void;
  /** Show a change at once that the server has already accepted. */
  update: (change: (data: T) => T) => void;
}

interface State<T> {
  data: T | null;
  error: ApiError | null;
  /** The request that `data` and `error` answer. */
  settled: unknown;
}

/**
 * Data from the API that is loaded when `load` changes (pass a `useCallback`) and again on
 * `refresh`. It keeps trying while a free instance wakes up. `null` loads nothing.
 */
export function useResource<T>(load: ((signal: AbortSignal) => Promise<T>) | null): Resource<T> {
  const [state, setState] = useState<State<T>>({ data: null, error: null, settled: null });
  const [version, setVersion] = useState(0);

  useEffect(() => {
    if (!load) return;
    const controller = new AbortController();
    const settled = load;
    retryWhileWaking(() => load(controller.signal), controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setState({ data, error: null, settled });
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted || isAbortError(caught)) return;
        setState((current) => ({ ...current, error: toApiError(caught), settled }));
      });
    return () => controller.abort();
  }, [load, version]);

  const refresh = useCallback(() => setVersion((value) => value + 1), []);
  const update = useCallback(
    (change: (data: T) => T) =>
      setState((current) => (current.data === null ? current : { ...current, data: change(current.data) })),
    [],
  );

  return { data: state.data, error: state.error, loading: load !== null && state.settled !== load, refresh, update };
}
