import { useCallback, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { useWorkspace } from "../components/shell/workspaceContext";
import { useNotice } from "../components/ui/noticeContext";
import { api, toApiError, type ApiError } from "../lib/api";
import { draftStore } from "../lib/draft";
import { newIdempotencyKey } from "../lib/ids";
import type { ResearchCreate } from "../lib/types";

export interface StartResearch {
  /** Resolves to whether the run was started. */
  start: (request: ResearchCreate) => Promise<boolean>;
  submitting: boolean;
  error: ApiError | null;
}

/**
 * Start a run in the workspace and open its live view. Retrying the same request after a
 * failure reuses the same Idempotency-Key, so a request that reached the server is never
 * duplicated.
 */
export function useStartResearch(): StartResearch {
  const navigate = useNavigate();
  const notify = useNotice();
  const { projects, usage } = useWorkspace();
  const refreshProjects = projects.refresh;
  const refreshUsage = usage.refresh;
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const inFlight = useRef(false);
  const pendingKey = useRef<{ payload: string; key: string } | null>(null);

  const start = useCallback(
    async (request: ResearchCreate) => {
      if (inFlight.current) return false;
      inFlight.current = true;
      setSubmitting(true);
      setError(null);
      const payload = JSON.stringify(request);
      if (pendingKey.current?.payload !== payload) {
        pendingKey.current = { payload, key: newIdempotencyKey() };
      }
      try {
        const job = await api.createResearch(request, pendingKey.current.key);
        pendingKey.current = null;
        if (job.cached) notify("The same request was answered recently. This is that report.");
        refreshUsage();
        refreshProjects();
        draftStore.clear();
        void navigate(`/research/${job.id}`);
        return true;
      } catch (caught) {
        setError(toApiError(caught));
        return false;
      } finally {
        inFlight.current = false;
        setSubmitting(false);
      }
    },
    [navigate, notify, refreshProjects, refreshUsage],
  );

  return { start, submitting, error };
}
