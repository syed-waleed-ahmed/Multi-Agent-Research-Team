import { Link2, TriangleAlert } from "lucide-react";
import { cn } from "../../lib/cn";
import { domainOf, safeHttpUrl } from "../../lib/format";
import type { CitationCheckOut } from "../../lib/types";

export const UNVERIFIED_LABEL = "Not found in retrieved search results — verify before relying on them";

/**
 * Result of the backend's citation check: which links in the report lead to pages
 * the web search returned. It says nothing about the statements next to the links, so
 * a full match gets no colour of success: a false report can pass this check.
 */
export function CitationPanel({ check }: { check: CitationCheckOut }) {
  const matched = check.matched.length;
  const unmatched = check.unmatched.length;
  const total = matched + unmatched;

  const warning = unmatched > 0;
  const Icon = warning ? TriangleAlert : Link2;

  return (
    <section
      aria-labelledby="citation-heading"
      data-testid="citation-panel"
      className={cn(
        "max-w-[68ch] rounded-[3px] border-l-4 px-4 py-3.5 text-sm leading-6",
        warning ? "border-warning bg-warning-soft" : "border-line-strong bg-surface-muted",
      )}
    >
      <div className="flex gap-3">
        <Icon
          aria-hidden="true"
          className={cn("mt-0.5 size-5 shrink-0", warning ? "text-warning" : "text-fg-subtle")}
        />
        <div className="min-w-0 flex-1">
          <h3 id="citation-heading" className="font-semibold text-fg">
            Citation check
          </h3>
          <p className="text-fg-muted">
            {total === 0 ? (
              "The report contains no links to check against the retrieved search results."
            ) : (
              <>
                <span className="font-semibold text-fg tabular-nums">
                  {matched} of {total}
                </span>{" "}
                {total === 1 ? "link in the report leads to a page" : "links in the report lead to pages"} that the web
                search returned.
              </>
            )}
          </p>

          {unmatched > 0 && (
            <div className="mt-3">
              <p className="font-semibold text-warning">{UNVERIFIED_LABEL}:</p>
              <ul className="mt-1.5 space-y-1">
                {check.unmatched.map((url) => {
                  const safe = safeHttpUrl(url);
                  return (
                    <li key={url} className="flex min-w-0 items-start gap-2">
                      <TriangleAlert aria-hidden="true" className="mt-1 size-3.5 shrink-0 text-warning" />
                      {safe ? (
                        <a
                          href={safe}
                          target="_blank"
                          rel="noopener noreferrer nofollow"
                          className="min-w-0 break-all text-fg underline decoration-warning/60 underline-offset-2 hover:decoration-warning"
                        >
                          {url}
                        </a>
                      ) : (
                        <span className="min-w-0 break-all text-fg">{url}</span>
                      )}
                      {domainOf(url) && <span className="sr-only">({domainOf(url)})</span>}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}

          <p className="mt-2 text-fg-muted">
            This checks where the links come from. It does not check whether a page supports the statement next to its
            link: open the source before you rely on a statement.
          </p>
        </div>
      </div>
    </section>
  );
}
