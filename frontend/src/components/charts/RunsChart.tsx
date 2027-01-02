import { ChevronRight } from "lucide-react";
import { useState } from "react";
import { axisTop } from "../../lib/axis";
import { cn } from "../../lib/cn";
import { formatPublished } from "../../lib/format";
import type { DayCount } from "../../lib/types";

const SERIES = [
  { key: "succeeded", label: "Completed", color: "bg-chart-done" },
  { key: "failed", label: "Failed", color: "bg-chart-failed" },
  { key: "cancelled", label: "Cancelled", color: "bg-chart-other" },
] as const;

const totalOf = (day: DayCount) => day.succeeded + day.failed + day.cancelled;

function Tooltip({ day, place }: { day: DayCount; place: number }) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        "pointer-events-none absolute bottom-full z-10 mb-2 w-max rounded-md border border-line-strong bg-surface px-3 py-2 text-sm",
        place < 0.25 ? "left-0" : place > 0.75 ? "right-0" : "left-1/2 -translate-x-1/2",
      )}
    >
      <p className="text-fg-muted">{formatPublished(day.date)}</p>
      {SERIES.filter(({ key }) => day[key] > 0).map(({ key, label, color }) => (
        <p key={key} className="flex items-center gap-2">
          <span className={cn("h-0.5 w-3", color)} />
          <span className="font-semibold tabular-nums">{day[key]}</span>
          <span className="text-fg-muted">{label.toLowerCase()}</span>
        </p>
      ))}
      {totalOf(day) === 0 && <p className="font-semibold">No runs</p>}
    </div>
  );
}

/** The runs by the day on which they were started, and how they ended. `days` has every day, also those without runs. */
export function RunsChart({ days }: { days: readonly DayCount[] }) {
  const [active, setActive] = useState<number | null>(null);
  const top = axisTop(Math.max(...days.map(totalOf)));
  const shown = SERIES.filter(({ key }) => key !== "cancelled" || days.some((day) => day.cancelled > 0));
  const middle = Math.floor(days.length / 2);

  return (
    <figure>
      <figcaption className="mb-4 flex flex-wrap gap-x-5 gap-y-1 text-sm text-fg-muted">
        {shown.map(({ key, label, color }) => (
          <span key={key} className="inline-flex items-center gap-2">
            <span aria-hidden="true" className={cn("size-2.5 rounded-[2px]", color)} />
            {label}
          </span>
        ))}
      </figcaption>
      <div className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-2">
        <div aria-hidden="true" className="flex h-40 flex-col justify-between text-right text-xs text-fg-subtle tabular-nums">
          {[top, top / 2, 0].map((tick) => (
            <span key={tick} className="-my-2.5">
              {tick}
            </span>
          ))}
        </div>
        <div aria-hidden="true" className="relative h-40" onPointerLeave={() => setActive(null)}>
          {[0, 50, 100].map((at) => (
            <span
              key={at}
              className={cn("absolute inset-x-0 h-px", at === 0 ? "bg-line-strong" : "bg-line")}
              style={{ bottom: `${at}%` }}
            />
          ))}
          <div className="absolute inset-0 flex">
            {days.map((day, index) => (
              <div
                key={day.date}
                className="relative flex h-full min-w-0 flex-1 flex-col justify-end px-px"
                onPointerEnter={() => setActive(index)}
              >
                <div
                  className={cn(
                    "mx-auto flex w-full max-w-6 flex-col-reverse gap-0.5 overflow-hidden rounded-t-sm",
                    active !== null && active !== index && "opacity-60",
                  )}
                  style={{ height: `${(totalOf(day) / top) * 100}%` }}
                >
                  {SERIES.filter(({ key }) => day[key] > 0).map(({ key, color }) => (
                    <span key={key} className={color} style={{ flexGrow: day[key] }} />
                  ))}
                </div>
                {active === index && <Tooltip day={day} place={index / days.length} />}
              </div>
            ))}
          </div>
        </div>
        <span />
        <div aria-hidden="true" className="mt-2 flex justify-between text-xs text-fg-subtle">
          {[days[0], days[middle], days.at(-1)].map(
            (day, index) => day && <span key={index}>{formatPublished(day.date)}</span>,
          )}
        </div>
      </div>
      <details className="group mt-3 text-sm">
        <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded-[3px] py-1 text-fg-muted hover:text-fg [&::-webkit-details-marker]:hidden">
          <ChevronRight aria-hidden="true" className="size-4 transition-transform group-open:rotate-90" />
          As a table
        </summary>
        {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a long table scrolls with the arrow keys */}
        <div role="region" aria-label="Runs by day" tabIndex={0} className="mt-2 max-h-72 overflow-y-auto border-y border-line">
          <table className="w-full max-w-lg text-left tabular-nums">
            <caption className="sr-only">Runs by day</caption>
            <thead>
              <tr>
                <th scope="col" className="py-1.5 pr-4 font-semibold">
                  Day
                </th>
                {SERIES.map(({ key, label }) => (
                  <th key={key} scope="col" className="py-1.5 pr-4 text-right font-semibold">
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {days
                .filter((day) => totalOf(day) > 0)
                .map((day) => (
                  <tr key={day.date}>
                    <th scope="row" className="py-1.5 pr-4 font-normal">
                      {formatPublished(day.date)}
                    </th>
                    {SERIES.map(({ key }) => (
                      <td key={key} className="py-1.5 pr-4 text-right">
                        {day[key]}
                      </td>
                    ))}
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
