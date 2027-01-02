import { Ban, CircleCheck, CircleX, Clock, LoaderCircle, Pin, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { cn } from "../../lib/cn";
import { formatDateTime, formatRelative } from "../../lib/format";
import { depthLabel, describeJobError, jobStatusLabel, lookup } from "../../lib/labels";
import { checked, currentStage, daysLeft } from "../../lib/runs";
import type { JobStatus, ProjectOut, RunOut } from "../../lib/types";

const STATUS: Record<JobStatus, { color: string; Icon: LucideIcon }> = {
  queued: { color: "text-fg-muted", Icon: Clock },
  running: { color: "text-accent", Icon: LoaderCircle },
  succeeded: { color: "text-success", Icon: CircleCheck },
  failed: { color: "text-danger", Icon: CircleX },
  cancelled: { color: "text-fg-muted", Icon: Ban },
};

/** A run that is deleted this soon says so, while there is time to pin it. */
const SOON_DAYS = 7;

/** What a reader wants to know next: who is at work, what was confirmed, or why it stopped. */
function outcome(run: RunOut): string {
  if (run.status === "queued") return run.queue_position ? `Number ${run.queue_position} in the queue` : "Queued";
  if (run.status === "running") {
    const agent = currentStage(run)?.agent;
    return agent ? `${agent} at work` : "Starting";
  }
  if (run.status === "failed") return describeJobError(run.error?.code ?? "", "").title;
  if (run.status === "cancelled") return jobStatusLabel(run.status);
  const result = checked(run.stats);
  return result ? `${result.confirmed} of ${result.total} statements confirmed` : jobStatusLabel(run.status);
}

interface RunItemProps {
  run: RunOut;
  now: number;
  projects: readonly ProjectOut[];
  /** In front of the topic, e.g. a checkbox. */
  lead?: ReactNode;
  /** A button with a text; on a phone it is under the facts, so that the topic keeps its width. */
  action?: ReactNode;
  /** At the end of the row, e.g. a button with an icon. */
  tool?: ReactNode;
}

/** One run in a list: the topic, what came of it, and where it belongs. */
export function RunItem({ run, now, projects, lead, action, tool }: RunItemProps) {
  const { color, Icon } = lookup(STATUS, run.status) ?? STATUS.queued;
  const project = projects.find((item) => item.id === run.project_id);
  const left = daysLeft(run.expires_at, now);
  return (
    <li
      data-testid="run"
      data-status={run.status}
      className="flex items-start gap-3 px-4 py-3.5 sm:px-5"
    >
      {lead}
      <div className="flex min-w-0 flex-1 flex-col gap-x-4 gap-y-2.5 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <p className="leading-6">
            <Link
              to={`/research/${run.id}`}
              className="line-clamp-3 font-semibold wrap-break-word text-fg underline decoration-transparent decoration-2 underline-offset-[3px] hover:decoration-accent-solid sm:line-clamp-2"
            >
              {run.topic}
            </Link>
          </p>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-4 gap-y-0.5 text-sm text-fg-muted">
            <span className={cn("inline-flex items-center gap-1.5 font-medium", color)}>
              <Icon aria-hidden="true" className={cn("size-4 shrink-0", run.status === "running" && "motion-safe:animate-spin")} />
              {outcome(run)}
            </span>
            {project && (
              <Link to={`/projects/${project.id}`} className="max-w-60 truncate hover:text-fg hover:underline">
                {project.name}
              </Link>
            )}
            <span>{depthLabel(run.options.depth)}</span>
            <time dateTime={run.created_at} title={formatDateTime(run.created_at)}>
              {formatRelative(run.created_at, now)}
            </time>
            {run.pinned && (
              <span className="inline-flex items-center gap-1">
                <Pin aria-hidden="true" className="size-3.5" />
                Pinned
              </span>
            )}
            {left !== null && left <= SOON_DAYS && (
              <span className="font-medium text-warning">
                {left === 0 ? "Deleted today" : `Deleted in ${left} ${left === 1 ? "day" : "days"}`}, unless pinned
              </span>
            )}
          </p>
        </div>
        {action}
      </div>
      {tool}
    </li>
  );
}
