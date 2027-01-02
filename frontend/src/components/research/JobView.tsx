import { Plus, RefreshCw } from "lucide-react";
import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { useDocumentTitle } from "../../hooks/useDocumentTitle";
import { useJob } from "../../hooks/useJob";
import { useStartResearch } from "../../hooks/useStartResearch";
import { api, toApiError, type ApiError } from "../../lib/api";
import { cn } from "../../lib/cn";
import { countOutcomes } from "../../lib/evidence";
import { isActive, isTerminal, type MetaOut, type ResultOut } from "../../lib/types";
import { useWorkspace } from "../shell/workspaceContext";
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
import { RunActions } from "./RunActions";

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
function LoadFailure({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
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
        It was deleted, or its time was over. Runs that are not pinned are deleted after a while, and an instance
        without persistent storage clears everything when it restarts.
      </p>
      <div className="mt-6 flex flex-wrap gap-2">
        <Link to="/research" className={buttonClasses("secondary")}>
          Your research
        </Link>
        <Link to="/research/new" className={buttonClasses("primary")}>
          <Plus aria-hidden="true" className="size-4" />
          Start new research
        </Link>
      </div>
    </div>
  );
}

const statementsOf = (count: number) => `${count} ${count === 1 ? "statement" : "statements"}`;

/** What the later agents handed over, counted from the evidence of the report. */
function outputsOf(result: ResultOut | null): Record<string, string> {
  const evidence = result?.evidence;
  if (!evidence) return {};
  const { supported, corrected, unchecked, removed } = countOutcomes(evidence.statements);
  const verdicts = [
    `${supported + corrected} confirmed`,
    corrected > 0 ? `${corrected} of them after a correction` : null,
    removed > 0 ? `${removed} removed` : null,
    unchecked > 0 ? `${unchecked} not checked` : null,
  ].filter(Boolean);
  return {
    ...(result.code_examples ? { coding: "Its example is part of the report." } : {}),
    writing: `${statementsOf(evidence.statements.length)} from ${evidence.findings.length} findings.`,
    checking: `${statementsOf(evidence.statements.length)}: ${verdicts.join(", ")}.`,
  };
}

interface JobViewProps {
  jobId: string;
  meta: MetaOut | null;
}

/** A run while it works and the report once it is finished. Mount with `key={jobId}`. */
export function JobView({ jobId, meta }: JobViewProps) {
  const { state, waiting, reload, applySnapshot, applyOwn } = useJob(jobId);
  const { job, result, own, events, connection, loadError, refreshError } = state;
  const { usage } = useWorkspace();
  const retry = useStartResearch();
  const [pending, setPending] = useState<"cancel" | "resume" | null>(null);
  const [actionError, setActionError] = useState<ApiError | null>(null);

  useDocumentTitle(job?.topic ?? (loadError?.status === 404 ? "Research not found" : "Research"));

  // A finished run makes room for the next one.
  const terminal = job ? isTerminal(job.status) : false;
  const refreshUsage = usage.refresh;
  useEffect(() => {
    if (terminal) refreshUsage();
  }, [terminal, refreshUsage]);

  const outputs = useMemo(() => outputsOf(result), [result]);

  if (loadError && !job) return <LoadFailure error={loadError} onRetry={reload} />;
  if (!job) return <JobSkeleton waiting={waiting} />;

  const active = isActive(job.status);
  const cancel = async () => {
    setPending("cancel");
    setActionError(null);
    try {
      applySnapshot(await api.cancel(jobId));
    } catch (caught) {
      const error = toApiError(caught);
      if (error.code !== "already_finished") setActionError(error);
      setPending(null);
    }
  };
  const resume = async () => {
    setPending("resume");
    setActionError(null);
    try {
      await api.resume(jobId);
      // The run is active again: follow it from the start.
      reload();
    } catch (caught) {
      setActionError(toApiError(caught));
    } finally {
      setPending(null);
    }
  };
  const startAgain = () => {
    const { topic, options } = job;
    void retry.start({ topic, ...options, project_id: own?.project_id ?? null });
  };

  const pipeline = (
    <RegionBoundary name="agents">
      <AgentPipeline job={job} agents={meta?.agents ?? []} events={events} outputs={outputs} />
    </RegionBoundary>
  );
  const activity = (
    <RegionBoundary name="activity log">
      <ActivityTimeline events={events} stages={job.stages} connection={connection} active={active} />
    </RegionBoundary>
  );

  return (
    <div className="space-y-6">
      <JobHeader
        job={job}
        connection={connection}
        own={own}
        onCancel={() => void cancel()}
        cancelling={pending === "cancel" && active}
      />
      <RunActions job={job} own={own} onOwnChange={applyOwn} />

      {active && actionError && <ErrorNotice error={actionError} />}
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
        onRetry={startAgain}
        onResume={own && job.resumable ? () => void resume() : null}
        busy={retry.submitting || pending === "resume"}
        error={retry.error ?? actionError}
      />

      {job.status !== "succeeded" ? (
        <>
          {pipeline}
          {activity}
        </>
      ) : result ? (
        <RegionBoundary name="results">
          <Suspense fallback={<ResultsSkeleton />}>
            <ResultsView
              result={result}
              jobId={job.id}
              ephemeral={meta?.persistence === "ephemeral"}
              agents={
                <div className="space-y-6">
                  {pipeline}
                  {activity}
                </div>
              }
            />
          </Suspense>
        </RegionBoundary>
      ) : (
        <ResultsSkeleton />
      )}
    </div>
  );
}
