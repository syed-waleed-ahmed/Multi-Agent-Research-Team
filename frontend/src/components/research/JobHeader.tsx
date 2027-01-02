import { CircleStop } from "lucide-react";
import { Link } from "react-router";
import { useNow } from "../../hooks/useNow";
import { cn } from "../../lib/cn";
import { formatDateTime, formatPublished, formatRelative } from "../../lib/format";
import { depthLabel, reportStyleLabel } from "../../lib/labels";
import type { ConnectionState } from "../../lib/jobState";
import { isActive, type ContinuedRun, type JobOut, type OwnRun } from "../../lib/types";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Spinner } from "../ui/Spinner";
import { textLinkClasses } from "../ui/styles";
import { ConnectionIndicator } from "./ConnectionIndicator";
import { JobStatusBadge } from "./JobStatusBadge";

/** The finished run that this one builds on. */
function Continues({ run }: { run: ContinuedRun }) {
  return (
    <p className="max-w-[68ch] text-sm leading-6 text-pretty wrap-break-word text-fg-muted">
      Continues{" "}
      {run.id ? (
        <Link to={`/research/${run.id}`} className={textLinkClasses}>
          {run.topic}
        </Link>
      ) : (
        <span className="font-medium text-fg">{run.topic}</span>
      )}{" "}
      from {formatPublished(run.finished_on)} with further questions.
    </p>
  );
}

/** A topic longer than this is a paragraph, and smaller letters keep the report near. */
const LONG_TOPIC = 80;

interface JobHeaderProps {
  job: JobOut;
  connection: ConnectionState;
  /** Null for a run of another workspace. */
  own: OwnRun | null;
  onCancel: () => void;
  cancelling: boolean;
}

export function JobHeader({ job, connection, own, onCancel, cancelling }: JobHeaderProps) {
  const now = useNow(30_000);
  const active = isActive(job.status);

  return (
    <header className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <JobStatusBadge status={job.status} />
        {job.cached && <Badge tone="accent">Answered with a recent report</Badge>}
        {own?.pinned && <Badge>Pinned</Badge>}
        {active && <ConnectionIndicator connection={connection} />}
      </div>

      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <h1
          className={cn(
            "min-w-0 max-w-[44rem] leading-tight font-extrabold tracking-[-0.02em] text-pretty wrap-break-word",
            job.topic.length > LONG_TOPIC ? "text-[1.375rem] sm:text-[1.625rem]" : "text-[1.75rem] sm:text-[2.125rem]",
          )}
        >
          {job.topic}
        </h1>
        {own && active && (
          <Button variant="danger" onClick={onCancel} disabled={cancelling} className="self-start print:hidden">
            {cancelling ? <Spinner /> : <CircleStop aria-hidden="true" className="size-4" />}
            {cancelling ? "Cancelling…" : "Cancel run"}
          </Button>
        )}
      </div>

      <dl className="flex flex-wrap gap-x-6 gap-y-1.5 text-sm print:hidden">
        <div className="flex gap-1.5">
          <dt className="text-fg-subtle">Depth</dt>
          <dd className="font-semibold">{depthLabel(job.options.depth)}</dd>
        </div>
        <div className="flex gap-1.5">
          <dt className="text-fg-subtle">Style</dt>
          <dd className="font-semibold">{reportStyleLabel(job.options.report_style)}</dd>
        </div>
        <div className="flex min-w-0 gap-1.5">
          <dt className="text-fg-subtle">Model</dt>
          <dd className="truncate font-semibold">{job.options.model}</dd>
        </div>
        <div className="flex gap-1.5">
          <dt className="text-fg-subtle">Created</dt>
          <dd className="font-medium" title={formatDateTime(job.created_at)}>
            <time dateTime={job.created_at}>{formatRelative(job.created_at, now)}</time>
          </dd>
        </div>
      </dl>

      {job.continues && <Continues run={job.continues} />}
      {job.options.instructions && (
        <p className="max-w-[68ch] border-l-[3px] border-line-strong pl-3 text-sm leading-6 wrap-break-word text-fg-muted print:hidden">
          <span className="font-medium text-fg">Instructions:</span> {job.options.instructions}
        </p>
      )}
    </header>
  );
}
