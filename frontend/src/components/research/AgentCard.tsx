import { Ban, CircleCheck, CircleDashed, CircleMinus, CircleX, LoaderCircle, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { useNow } from "../../hooks/useNow";
import { parseServerDate, serverNow } from "../../lib/clock";
import { cn } from "../../lib/cn";
import { formatClock, formatDuration } from "../../lib/format";
import { lookup, readable, stageStatusLabel } from "../../lib/labels";
import type { StageOut, StageStatus } from "../../lib/types";

/** How the sign-off mark and the status label look for each stage status. */
interface StatusStyle {
  color: string;
  Icon: LucideIcon;
  mark?: "done" | "active" | "failed";
}

const STATUS_STYLE: Record<StageStatus, StatusStyle> = {
  pending: { color: "text-fg-subtle", Icon: CircleDashed },
  running: { color: "text-accent", Icon: LoaderCircle, mark: "active" },
  completed: { color: "text-success", Icon: CircleCheck, mark: "done" },
  failed: { color: "text-danger", Icon: CircleX, mark: "failed" },
  cancelled: { color: "text-fg-muted", Icon: Ban },
  skipped: { color: "text-fg-subtle", Icon: CircleMinus },
};

/** An agent at work that is silent for this long may hang, and the reader should know. */
const QUIET_SECONDS = 90;

interface AgentCardProps {
  stage: StageOut;
  /** 1-based position in the pipeline. */
  step: number;
  /** What the agent does, in one sentence. */
  task?: string;
  /** What the agent has produced so far. */
  children?: ReactNode;
  /** When the run was last heard of; only needed while the agent works. */
  lastSign?: string | null;
  /** The job has ended: a stage still pending will never run. */
  jobFinished?: boolean;
  /** Last agent on the slip: nothing is handed on after it. */
  last?: boolean;
}

/**
 * One agent's line on the routing slip: its real status, timing and counters,
 * straight from the job snapshot. The spine below the sign-off mark fills
 * once this agent has finished and handed its work to the next one.
 */
export function AgentCard({ stage, step, task, children, lastSign = null, jobFinished = false, last = false }: AgentCardProps) {
  const running = stage.status === "running";
  const now = useNow(1000, running);
  const neverRan = jobFinished && stage.status === "pending";
  const { color, Icon, mark } =
    lookup(STATUS_STYLE, neverRan ? "skipped" : stage.status) ?? STATUS_STYLE.pending;
  const statusLabel = neverRan ? "Not run" : stageStatusLabel(stage.status);

  const started = parseServerDate(stage.started_at);
  const finished = parseServerDate(stage.finished_at);
  const quiet = running ? Math.floor((serverNow(now) - (parseServerDate(lastSign) ?? Number.POSITIVE_INFINITY)) / 1000) : 0;
  const facts: [label: string, value: string | number][] = [];
  if (started !== null && running) {
    facts.push(["Elapsed", formatClock((serverNow(now) - started) / 1000)]);
  } else if (started !== null && finished !== null) {
    const label = stage.status === "completed" ? "Took" : "Ran for";
    facts.push([label, formatDuration(Math.max(0, finished - started) / 1000)]);
  }
  // A counter that stays at zero says nothing about an agent that never searches.
  if (stage.searches > 0) facts.push(["Web searches", stage.searches]);
  if (stage.pages > 0) facts.push(["Pages read", stage.pages]);
  if (stage.llm_calls > 0) facts.push(["Model requests", stage.llm_calls]);

  return (
    <article
      aria-labelledby={`agent-${stage.stage}-name`}
      data-stage={stage.stage}
      data-status={stage.status}
      className="relative grid grid-cols-[2rem_minmax(0,1fr)] gap-x-4 px-4 py-4 [--slip-x:2rem] sm:px-5 sm:[--slip-x:2.25rem]"
    >
      <span className="slip-mark" data-state={mark}>
        <span className="sr-only">Step </span>
        {step}
      </span>
      {!last && (
        <span aria-hidden="true" className="slip-spine" data-state={stage.status === "completed" ? "done" : undefined} />
      )}

      <div className="min-w-0">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5">
          <h3 id={`agent-${stage.stage}-name`} className="text-base leading-8 font-bold">
            {stage.agent || readable(stage.stage)}
          </h3>
          <span className={cn("inline-flex items-center gap-1.5 text-sm font-semibold", color)}>
            <Icon aria-hidden="true" className={cn("size-4", running && "motion-safe:animate-spin")} />
            {statusLabel}
          </span>
        </div>
        {task && <p className="max-w-[68ch] text-sm leading-6 text-fg-muted">{task}</p>}

        {facts.length > 0 && (
          <dl className="mt-1.5 flex flex-wrap gap-x-5 gap-y-1 text-sm">
            {facts.map(([label, value]) => (
              <div key={label} className="flex gap-1.5">
                <dt className="text-fg-subtle">{label}</dt>
                <dd className="font-semibold tabular-nums" aria-live="off">
                  {value}
                </dd>
              </div>
            ))}
          </dl>
        )}
        {stage.attempts > 1 && (
          <p className="mt-1 text-sm text-fg-muted">Started {stage.attempts} times, because the run was continued.</p>
        )}
        {quiet >= QUIET_SECONDS && (
          <p className="mt-1 text-sm text-warning">
            No news for {formatClock(quiet)}. A model can take this long to answer on a free plan; the run stops by itself
            when its time is over.
          </p>
        )}
        {children}
      </div>
    </article>
  );
}
