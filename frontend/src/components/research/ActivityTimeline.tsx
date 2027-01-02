import {
  Ban,
  CircleCheck,
  CircleDot,
  CircleX,
  Clock,
  Cpu,
  ArrowRightLeft,
  CircleMinus,
  FileText,
  FileX2,
  Hourglass,
  Play,
  Quote,
  RotateCcw,
  Search,
  SearchX,
  Sparkles,
} from "lucide-react";
import { useEffect, useMemo, useRef } from "react";
import { cn } from "../../lib/cn";
import { formatTime } from "../../lib/format";
import { buildTimeline, type ConnectionState, type TimelineItem, type TimelineKind, type TimelineTone } from "../../lib/jobState";
import type { EventOut, StageOut } from "../../lib/types";
import { Spinner } from "../ui/Spinner";
import { sheetClasses } from "../ui/styles";

const KIND_ICONS: Record<TimelineKind, typeof Search> = {
  queued: Clock,
  run: Play,
  stage_started: CircleDot,
  stage_completed: CircleCheck,
  stage_failed: CircleX,
  stage_skipped: CircleMinus,
  llm: Cpu,
  search: Search,
  search_failed: SearchX,
  page: FileText,
  page_failed: FileX2,
  findings: Quote,
  retry: RotateCcw,
  wait: Hourglass,
  fallback: ArrowRightLeft,
  completed: Sparkles,
  failed: CircleX,
  cancelled: Ban,
  other: CircleDot,
};

const TONE_STYLES: Record<TimelineTone, string> = {
  neutral: "text-fg-subtle",
  info: "text-accent",
  success: "text-success",
  warning: "text-warning",
  danger: "text-danger",
};

/** One line of the run log: when, what kind of event, and what happened. */
function TimelineEntry({ item, stages }: { item: TimelineItem; stages: readonly StageOut[] }) {
  const Icon = KIND_ICONS[item.kind];
  const stageAgent = stages.find((stage) => stage.stage === item.stage)?.agent;
  // Stage events already name their agent ("Researcher started").
  const agent = stageAgent && !item.title.includes(stageAgent) ? stageAgent : null;
  return (
    <li className="grid grid-cols-[5.25rem_1rem_minmax(0,1fr)] items-start gap-x-3 py-1.5" data-kind={item.kind}>
      <time dateTime={item.timestamp} className="pt-px text-xs text-fg-subtle tabular-nums">
        {formatTime(item.timestamp)}
      </time>
      <Icon aria-hidden="true" className={cn("mt-0.5 size-4", TONE_STYLES[item.tone])} />
      <div className="min-w-0">
        <p className="text-sm wrap-break-word text-fg">
          <span className="font-medium">{item.title}</span>
          {agent && <span className="text-fg-subtle"> {agent}</span>}
        </p>
        {item.detail && <p className="text-sm wrap-break-word text-fg-muted">{item.detail}</p>}
      </div>
    </li>
  );
}

interface ActivityTimelineProps {
  events: EventOut[];
  stages: readonly StageOut[];
  connection: ConnectionState;
  active: boolean;
}

/** The real event log of the run: searches, model requests, retries, fallbacks and errors. */
export function ActivityTimeline({ events, stages, connection, active }: ActivityTimelineProps) {
  const items = useMemo(() => buildTimeline(events), [events]);
  const listRef = useRef<HTMLDivElement>(null);

  // Keep the newest entry in view while the run is live, unless the reader scrolled up.
  useEffect(() => {
    const container = listRef.current;
    if (!container || !active) return;
    const distance = container.scrollHeight - container.scrollTop - container.clientHeight;
    if (distance < 160) container.scrollTop = container.scrollHeight;
  }, [items.length, active]);

  const searches = events.filter((event) => event.type === "search").length;

  return (
    <section aria-labelledby="activity-heading" className={cn(sheetClasses, "print:hidden")}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-line px-4 py-3 sm:px-5">
        <h2 id="activity-heading" className="text-sm font-semibold">
          Activity
        </h2>
        <p className="text-sm text-fg-muted tabular-nums">
          {items.length > 0 ? `${events.length} events, ${searches} web ${searches === 1 ? "search" : "searches"}` : ""}
        </p>
      </div>
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a long list scrolls with the arrow keys */}
      <div ref={listRef} role="region" aria-label="Activity log" tabIndex={0} className="max-h-104 overflow-y-auto px-4 py-3 sm:px-5">
        {items.length === 0 ? (
          <p className="flex items-center gap-2 text-sm text-fg-muted">
            {connection === "connecting" || connection === "reconnecting" ? (
              <>
                <Spinner />
                Connecting to the activity stream…
              </>
            ) : (
              "No activity recorded yet."
            )}
          </p>
        ) : (
          <ol aria-label="Run events">
            {items.map((item) => (
              <TimelineEntry key={item.key} item={item} stages={stages} />
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}
