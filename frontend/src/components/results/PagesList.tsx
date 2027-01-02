import { describePaper, pageFacts } from "../../lib/evidence";
import { safeHttpUrl } from "../../lib/format";
import type { PageOut } from "../../lib/types";

function PageItem({ page }: { page: PageOut }) {
  const url = safeHttpUrl(page.url);
  const facts = [pageFacts(page.url, page), page.problem].filter(Boolean);
  const paper = page.paper ? describePaper(page.paper) : "";
  return (
    <li className="grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-2 py-3.5 break-inside-avoid">
      <span className="leading-6 font-bold text-accent tabular-nums">{page.number}</span>
      <div className="min-w-0">
        {url ? (
          <a
            href={url}
            target="_blank"
            rel="noopener noreferrer nofollow"
            className="print-url leading-6 font-semibold wrap-break-word text-fg underline decoration-accent-solid decoration-2 underline-offset-[3px] hover:bg-accent-soft"
          >
            {page.title || page.url}
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
        ) : (
          <span className="leading-6 font-semibold wrap-break-word">{page.title || page.url}</span>
        )}
        {paper && <p className="mt-0.5 text-sm wrap-break-word text-fg-muted">{paper}</p>}
        <p className="mt-0.5 text-sm wrap-break-word text-fg-subtle">{facts.join(", ")}</p>
      </div>
    </li>
  );
}

/** The pages of a run: what the report cites, what was read besides, and what stayed closed. */
export function PagesList({ pages, queries }: { pages: readonly PageOut[]; queries: readonly string[] }) {
  const groups = [
    {
      title: "Cited in the report",
      pages: pages.filter((page) => page.number !== null).sort((a, b) => (a.number ?? 0) - (b.number ?? 0)),
      printed: true,
    },
    { title: "Read, but not cited", pages: pages.filter((page) => page.number === null && !page.problem), printed: false },
    { title: "Could not be read", pages: pages.filter((page) => page.problem), printed: false },
  ].filter((group) => group.pages.length > 0);

  return (
    <div className="max-w-[72ch] space-y-8">
      {groups.map((group) => (
        <section key={group.title} aria-label={group.title} className={group.printed ? undefined : "print:hidden"}>
          <h3 className="text-base font-bold">
            {group.title} <span className="font-medium text-fg-subtle tabular-nums">{group.pages.length}</span>
          </h3>
          <ol className="mt-2 divide-y divide-line border-y border-line">
            {group.pages.map((page) => (
              <PageItem key={page.url} page={page} />
            ))}
          </ol>
        </section>
      ))}
      {queries.length > 0 && (
        <section aria-label="Web searches" className="print:hidden">
          <h3 className="text-base font-bold">
            Web searches <span className="font-medium text-fg-subtle tabular-nums">{queries.length}</span>
          </h3>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-6 text-fg-muted marker:text-accent">
            {queries.map((query, index) => (
              <li key={`${query}-${index}`} className="wrap-break-word">
                {query}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
