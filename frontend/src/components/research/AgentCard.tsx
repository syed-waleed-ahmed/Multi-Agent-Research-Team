import { Ban, CircleCheck, CircleDashed, CircleMinus, CircleX, LoaderCircle, type LucideIcon } from "lucide-react";
import { useNow } from "../../hooks/useNow";
import { parseServerDate, serverNow } from "../../lib/clock";
import { cn } from "../../lib/cn";
import { formatClock, formatDuration, formatTime } from "../../lib/format";
import { lookup, stageInfo, stageStatusLabel } from "../../lib/labels";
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
};
const SKIPPED_STYLE: StatusStyle = { color: "text-fg-subtle", Icon: CircleMinus };

interface AgentCardProps {
  stage: StageOut;
  /** 1-based position in the pipeline. */
  step: number;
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
export function AgentCard({ stage, step, jobFinished = false, last = false }: AgentCardProps) {
  const running = stage.status === "running";
  const now = useNow(1000, running);
  const info = stageInfo(stage.stage);
  const skipped = jobFinished && stage.status === "pending";
  const { color, Icon, mark } = skipped ? SKIPPED_STYLE : (lookup(STATUS_STYLE, stage.status) ?? STATUS_STYLE.pending);
  const statusLabel = skipped ? "Not run" : stageStatusLabel(stage.status);

  const started = parseServerDate(stage.started_at);
  const finished = parseServerDate(stage.finished_at);
  let timing: { label: string; value: string } | null = null;
  if (started !== null && running) {
    timing = { label: "Elapsed", value: formatClock((serverNow(now) - started) / 1000) };
  } else if (started !== null && finished !== null) {
    timing = {
      label: stage.status === "completed" ? "Took" : "Ran for",
      value: formatDuration(Math.max(0, finished - started) / 1000),
    };
  }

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
            {stage.agent || info.agent}
          </h3>
          <span className={cn("inline-flex items-center gap-1.5 text-sm font-semibold", color)}>
            <Icon aria-hidden="true" className={cn("size-4", running && "motion-safe:animate-spin")} />
            {statusLabel}
          </span>
        </div>
        {info.role && <p className="text-sm leading-6 text-fg-muted">{info.role}</p>}

        <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4">
          <div>
            <dt className="text-xs text-fg-subtle">Started</dt>
            <dd className="font-medium tabular-nums">{started !== null ? formatTime(stage.started_at) : "Not yet"}</dd>
          </div>
          <div>
            <dt className="text-xs text-fg-subtle">{timing?.label ?? "Duration"}</dt>
            <dd className="font-medium tabular-nums" aria-live="off">
              {timing?.value ?? "—"}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-fg-subtle">Web searches</dt>
            <dd className="font-medium tabular-nums">{stage.searches}</dd>
          </div>
          <div>
            <dt className="text-xs text-fg-subtle">Model requests</dt>
            <dd className="font-medium tabular-nums">{stage.llm_calls}</dd>
          </div>
          {stage.attempts > 1 && (
            <div className="col-span-full">
              <dt className="sr-only">Attempts</dt>
              <dd className="text-sm text-warning">Attempt {stage.attempts} (switched provider after an error)</dd>
            </div>
          )}
        </dl>
      </div>
    </article>
  );
}
