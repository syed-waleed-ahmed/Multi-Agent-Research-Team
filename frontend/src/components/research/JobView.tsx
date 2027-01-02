import { Plus, RefreshCw, Trash } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { useDocumentTitle } from "../../hooks/useDocumentTitle";
import { useHistory } from "../../hooks/useHistory";
import { useJob } from "../../hooks/useJob";
import { useStartResearch } from "../../hooks/useStartResearch";
import { api, toApiError, type ApiError } from "../../lib/api";
import { cn } from "../../lib/cn";
import { historyStore } from "../../lib/history";
import { isActive, isTerminal, type MetaOut } from "../../lib/types";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { RegionBoundary } from "../ui/RegionBoundary";
import { Skeleton } from "../ui/Skeleton";
import { buttonClasses, sheetClasses } from "../ui/styles";
import { ActivityTimeline } from "./ActivityTimeline";
import { AgentPipeline } from "./AgentPipeline";
import { ErrorNotice } from "./ErrorNotice";
import { JobHeader } from "./JobHeader";
import { JobOutcome } from "./JobOutcome";

const ResultsView = lazy(() => import("../results/ResultsView"));

function JobSkeleton({ waiting }: { waiting: boolean }) {
  return (
    <div aria-busy="true" className="space-y-6">
      {waiting ? (
        <Alert role="status">The server is not answering yet. Trying again automatically.</Alert>
      ) : (
        <span className="sr-only">Loading research…</span>
      )}
      <Skeleton className="h-6 w-28" />
      <Skeleton className="h-9 w-3/4" />
      <Skeleton className="h-4 w-1/2" />
      <Skeleton className="h-80" />
      <Skeleton className="h-48" />
    </div>
  );
}

function ResultsSkeleton() {
  return (
    <div aria-busy="true" className="space-y-3">
      <span className="sr-only">Loading report…</span>
      <Skeleton className="h-10 w-full" />
      <Skeleton className="h-64 w-full" />
    </div>
  );
}

/** Shown instead of a job that could not be loaded: it is gone, or the request failed. */
function LoadFailure({ jobId, error, onRetry }: { jobId: string; error: ApiError; onRetry: () => void }) {
  const navigate = useNavigate();
  const inHistory = useHistory().some((entry) => entry.id === jobId);

  if (error.status !== 404) {
    return (
      <ErrorNotice
        error={error}
        actions={
          <Button variant="secondary" onClick={onRetry}>
            <RefreshCw aria-hidden="true" className="size-4" />
            Try again
          </Button>
        }
      />
    );
  }

  return (
    <div className={cn(sheetClasses, "px-5 py-10 sm:px-8")}>
      <h1 className="text-[1.75rem] leading-tight font-extrabold tracking-[-0.02em]">
        This research is no longer available
      </h1>
      <p className="mt-3 max-w-[60ch] text-[0.9375rem] leading-7 text-fg-muted">
        Finished research is kept for a limited time, and instances without persistent storage clear it when they
        restart. Download reports you want to keep.
      </p>
      <div className="mt-6 flex flex-wrap gap-2">
        {inHistory && (
          <Button
            variant="secondary"
            onClick={() => {
              historyStore.remove(jobId);
              void navigate("/research");
            }}
          >
            <Trash aria-hidden="true" className="size-4" />
            Remove from history
          </Button>
        )}
        <Link to="/research" className={buttonClasses("primary")}>
          <Plus aria-hidden="true" className="size-4" />
          Start new research
        </Link>
      </div>
    </div>
  );
}

interface JobViewProps {
  jobId: string;
  meta: MetaOut | null;
  /** Called once when the job reaches a final state (e.g. to refresh the quota). */
  onFinished?: () => void;
}

/** Live monitoring and results for one job. Mount with `key={jobId}`. */
export function JobView({ jobId, meta, onFinished }: JobViewProps) {
  const { state, waiting, reload, applySnapshot } = useJob(jobId);
  const { job, result, events, connection, loadError, refreshError } = state;
  const history = useHistory();
  const entry = history.find((item) => item.id === jobId);
  const ownerToken = entry?.owner_token ?? null;
  const retry = useStartResearch(onFinished);
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<ApiError | null>(null);

  useDocumentTitle(job?.topic ?? (loadError?.status === 404 ? "Research not found" : "Research"));

  const terminal = job ? isTerminal(job.status) : false;
  useEffect(() => {
    if (terminal) onFinished?.();
  }, [terminal, onFinished]);

  const cancel = useCallback(async () => {
    if (!ownerToken) return;
    setCancelling(true);
    setCancelError(null);
    try {
      applySnapshot(await api.cancel(jobId, ownerToken));
    } catch (caught) {
      const error = toApiError(caught);
      if (error.code !== "already_finished") setCancelError(error);
      setCancelling(false);
    }
  }, [applySnapshot, jobId, ownerToken]);

  if (loadError && !job) {
    return <LoadFailure jobId={jobId} error={loadError} onRetry={reload} />;
  }
  if (!job) return <JobSkeleton waiting={waiting} />;

  const active = isActive(job.status);
  const showCancelling = cancelling && active;

  return (
    <div className="space-y-6">
      <JobHeader
        job={job}
        connection={connection}
        cached={entry?.cached === true}
        onCancel={ownerToken ? () => void cancel() : null}
        cancelling={showCancelling}
      />

      {cancelError && <ErrorNotice error={cancelError} />}
      {loadError && <ErrorNotice error={loadError} />}
      {refreshError && active && (
        <Alert tone="warning" role="status">
          Having trouble reaching the server ({refreshError.message}). Still retrying automatically.
        </Alert>
      )}

      {job.status === "queued" && (
        <Alert tone="info" role="status" title="Waiting in the queue">
          {job.queue_position
            ? `Your research is number ${job.queue_position} in line. This instance runs a limited number of jobs at once to stay within free-tier quotas.`
            : "Your research will start as soon as a worker is free."}
        </Alert>
      )}

      <JobOutcome
        job={job}
        retrying={retry.submitting}
        retryError={retry.error}
        onRetry={() =>
          void retry.start({
            topic: job.topic,
            instructions: job.options.instructions,
            depth: job.options.depth,
            report_style: job.options.report_style,
            model: job.options.model,
          })
        }
      />

      <RegionBoundary name="agents">
        <AgentPipeline job={job} agents={meta?.agents ?? []} events={events} />
      </RegionBoundary>

      {job.status === "succeeded" &&
        (result ? (
          <RegionBoundary name="results">
            <Suspense fallback={<ResultsSkeleton />}>
              <ResultsView result={result} jobId={job.id} ephemeral={meta?.persistence === "ephemeral"} />
            </Suspense>
          </RegionBoundary>
        ) : (
          <ResultsSkeleton />
        ))}

      <RegionBoundary name="activity log">
        <ActivityTimeline events={events} stages={job.stages} connection={connection} active={active} />
      </RegionBoundary>
    </div>
  );
}
