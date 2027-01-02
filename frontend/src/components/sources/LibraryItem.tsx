import { ChevronRight } from "lucide-react";
import { Link } from "react-router";
import { domainOf, formatPublished, formatRelative, safeHttpUrl } from "../../lib/format";
import { sourceKindLabel } from "../../lib/labels";
import type { LibrarySource, SourceUse } from "../../lib/types";
import { textLinkClasses } from "../ui/styles";

const describeUse = (use: SourceUse) =>
  use.number === null
    ? "read, not cited"
    : `source ${use.number}, for ${use.statements} ${use.statements === 1 ? "statement" : "statements"}`;

/** A page with every run that read it. */
export function LibraryItem({ source, now }: { source: LibrarySource; now: number }) {
  const url = safeHttpUrl(source.url);
  const title = source.title || domainOf(source.url) || source.url;
  const facts = [
    domainOf(source.url),
    source.kind ? sourceKindLabel(source.kind) : null,
    formatPublished(source.published),
  ].filter(Boolean);
  const { runs, statements } = source;
  return (
    <li className="px-4 py-3.5 sm:px-5">
      {url ? (
        <a
          href={url}
          target="_blank"
          rel="noopener noreferrer nofollow"
          className="font-semibold wrap-break-word underline decoration-accent-solid decoration-2 underline-offset-[3px] hover:bg-accent-soft"
        >
          {title}
          <span className="sr-only"> (opens in a new tab)</span>
        </a>
      ) : (
        <span className="font-semibold wrap-break-word">{title}</span>
      )}
      <p className="mt-0.5 text-sm wrap-break-word text-fg-muted">{facts.join(", ")}</p>
      {source.problem && (
        <p className="mt-0.5 text-sm text-warning">Could not be read the last time: {source.problem}</p>
      )}
      <details className="group mt-1.5 text-sm">
        <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded-[3px] text-fg-muted hover:text-fg [&::-webkit-details-marker]:hidden">
          <ChevronRight aria-hidden="true" className="size-4 transition-transform group-open:rotate-90" />
          {statements > 0 ? `Cited for ${statements} ${statements === 1 ? "statement" : "statements"}` : "Never cited"}
          {`, ${runs.length === 1 ? "in 1 run" : `in ${runs.length} runs`}, last used ${formatRelative(source.last_used, now)}`}
        </summary>
        <ul className="mt-1.5 space-y-1 pl-5 leading-6">
          {runs.map((use) => (
            <li key={use.job_id} className="wrap-break-word">
              <Link to={`/research/${use.job_id}`} className={textLinkClasses}>
                {use.topic}
              </Link>
              <span className="text-fg-muted">: {describeUse(use)}</span>
            </li>
          ))}
        </ul>
      </details>
    </li>
  );
}
