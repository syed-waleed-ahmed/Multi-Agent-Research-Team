import type { ReactNode } from "react";
import { cn } from "../../lib/cn";
import { domainOf, safeHttpUrl } from "../../lib/format";

interface MarginSource {
  number: number;
  url: string;
  title: string;
}

/**
 * The cited pages beside the report on wide screens, with the numbers of the text, so a
 * reader can place a source without leaving the sentence. The Sources tab holds the detail.
 */
export function SourceMargin({ sources }: { sources: readonly MarginSource[] }) {
  if (sources.length === 0) return null;
  return (
    <aside
      aria-labelledby="margin-sources-heading"
      className="hidden self-start border-l border-line pl-5 xl:sticky xl:top-6 xl:block print:hidden"
    >
      <h3 id="margin-sources-heading" className="text-sm font-semibold">
        Cited sources
      </h3>
      <ol className="mt-3 space-y-3 text-sm">
        {sources.map((source) => {
          const url = safeHttpUrl(source.url);
          const domain = domainOf(source.url);
          return (
            <li key={source.number} className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-1.5">
              <span className="leading-5 font-bold text-accent tabular-nums">{source.number}</span>
              <div className="min-w-0 leading-5">
                {url ? (
                  <a
                    href={url}
                    target="_blank"
                    rel="noopener noreferrer nofollow"
                    className="font-medium wrap-break-word text-fg underline decoration-transparent underline-offset-2 hover:decoration-accent-solid"
                  >
                    {source.title || domain || source.url}
                    <span className="sr-only"> (opens in a new tab)</span>
                  </a>
                ) : (
                  <span className="font-medium wrap-break-word">{source.title || source.url}</span>
                )}
                {domain && <p className="mt-0.5 wrap-break-word text-fg-subtle">{domain}</p>}
              </div>
            </li>
          );
        })}
      </ol>
    </aside>
  );
}

interface ReportGridProps {
  /** The margin shows evidence, which needs more room than the list of sources. */
  evidence?: boolean;
  children: ReactNode;
}

/** The report with a margin beside it on wide screens. */
export function ReportGrid({ evidence = false, children }: ReportGridProps) {
  return (
    <div
      className={cn("grid gap-10", evidence ? "xl:grid-cols-[minmax(0,1fr)_21rem]" : "xl:grid-cols-[minmax(0,1fr)_13rem]")}
    >
      {children}
    </div>
  );
}
