import { CircleCheck, Search } from "lucide-react";
import { domainOf, formatPublished, normalizeUrl, safeHttpUrl } from "../../lib/format";
import type { SourceOut } from "../../lib/types";
import { Badge } from "../ui/Badge";

interface SourcesListProps {
  sources: SourceOut[];
  /** Report links that matched a retrieved source (citation check). */
  citedUrls: readonly string[];
  queries: readonly string[];
}

/**
 * Every source that the search of an older run returned, with the query that found it.
 * The numbers are the ones shown after links in the report.
 */
export function SourcesList({ sources, citedUrls, queries }: SourcesListProps) {
  const cited = new Set(citedUrls.map(normalizeUrl));

  return (
    <div className="max-w-[72ch] space-y-6">
      <div>
        <h3 className="text-base font-bold">Sources retrieved during research</h3>
        <p className="mt-1 text-sm leading-6 text-fg-muted">
          Results returned by web search for this run. They were not independently fact-checked.
        </p>
      </div>

      {sources.length === 0 ? (
        <p className="rounded-[3px] border border-dashed border-line-strong px-4 py-6 text-sm text-fg-muted">
          No web sources were retrieved for this report.
        </p>
      ) : (
        <ol className="divide-y divide-line border-y border-line">
          {sources.map((source, index) => {
            const url = safeHttpUrl(source.url);
            const domain = domainOf(source.url);
            const published = formatPublished(source.published);
            const isCited = cited.has(normalizeUrl(source.url));
            const facts = [domain, published, source.provider ? `via ${source.provider}` : null].filter(Boolean);
            return (
              <li
                key={`${source.url}-${index}`}
                className="grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-2 py-4 break-inside-avoid"
              >
                <span className="text-base leading-6 font-bold text-accent tabular-nums">{index + 1}</span>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                    {url ? (
                      <a
                        href={url}
                        target="_blank"
                        rel="noopener noreferrer nofollow"
                        className="print-url min-w-0 leading-6 font-semibold wrap-break-word text-fg underline decoration-accent-solid decoration-2 underline-offset-[3px] hover:bg-accent-soft"
                      >
                        {source.title || domain || source.url}
                        <span className="sr-only"> (opens in a new tab)</span>
                      </a>
                    ) : (
                      <span className="leading-6 font-semibold wrap-break-word">{source.title || source.url}</span>
                    )}
                    {isCited && (
                      <span className="inline-flex items-center gap-1 text-sm font-semibold text-success">
                        <CircleCheck aria-hidden="true" className="size-4 shrink-0 self-center" />
                        Cited in report
                      </span>
                    )}
                  </div>
                  {facts.length > 0 && <p className="mt-0.5 text-sm text-fg-subtle">{facts.join(", ")}</p>}
                  {source.snippet && (
                    <p className="mt-2 font-serif text-[0.9375rem] leading-relaxed wrap-break-word text-fg-muted">
                      {source.snippet}
                    </p>
                  )}
                  {source.query && (
                    <p className="mt-2 inline-flex max-w-full items-center gap-1.5 text-sm text-fg-subtle">
                      <Search aria-hidden="true" className="size-3.5 shrink-0" />
                      <span className="wrap-break-word">Found by the query “{source.query}”</span>
                    </p>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      )}

      {queries.length > 0 && (
        <div>
          <h3 className="text-sm font-semibold">Search queries executed ({queries.length})</h3>
          <ul className="mt-2 flex flex-wrap gap-2">
            {queries.map((query, index) => (
              <li key={`${query}-${index}`} className="max-w-full">
                <Badge className="max-w-full font-medium">
                  <span className="wrap-break-word">{query}</span>
                </Badge>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
