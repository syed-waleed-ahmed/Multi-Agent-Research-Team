import { useCallback, useState } from "react";
import { api, toApiError, type ApiError } from "../../lib/api";
import type { RunOut } from "../../lib/types";
import { useNotice } from "../ui/noticeContext";

export interface RunActions {
  pin: (run: Pick<RunOut, "id" | "pinned">) => Promise<void>;
  resume: (id: string) => Promise<void>;
  /** The run that is being changed. */
  busy: string | null;
  error: ApiError | null;
}

/** What can be done with a run of a list without a dialog. */
export function useRunActions(onChanged: () => void): RunActions {
  const notify = useNotice();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  const attempt = useCallback(
    async (id: string, action: () => Promise<unknown>, done: string) => {
      setBusy(id);
      setError(null);
      try {
        await action();
        notify(done);
      } catch (caught) {
        setError(toApiError(caught));
      } finally {
        setBusy(null);
        onChanged();
      }
    },
    [notify, onChanged],
  );

  const pin = useCallback(
    ({ id, pinned }: Pick<RunOut, "id" | "pinned">) =>
      attempt(
        id,
        () => api.changeRun(id, { pinned: !pinned }),
        pinned ? "The run is no longer pinned." : "The run is pinned and will not be deleted.",
      ),
    [attempt],
  );
  const resume = useCallback(
    (id: string) => attempt(id, () => api.resume(id), "The run goes on where it stopped."),
    [attempt],
  );

  return { pin, resume, busy, error };
}
