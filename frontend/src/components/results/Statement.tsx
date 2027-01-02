import { CircleCheck, CircleHelp, CircleX, Pencil, type LucideIcon } from "lucide-react";
import { cn } from "../../lib/cn";
import { describeProblem, pageFacts } from "../../lib/evidence";
import { domainOf, normalizeUrl, safeHttpUrl } from "../../lib/format";
import { lookup, outcomeLabel } from "../../lib/labels";
import type { PageOut, QuoteOut, StatementOut, StatementOutcome } from "../../lib/types";
import { Badge } from "../ui/Badge";
import { textLinkClasses } from "../ui/styles";

const OUTCOME_STYLE: Record<StatementOutcome, { color: string; Icon: LucideIcon }> = {
  supported: { color: "text-success", Icon: CircleCheck },
  corrected: { color: "text-accent", Icon: Pencil },
  unchecked: { color: "text-warning", Icon: CircleHelp },
  removed: { color: "text-danger", Icon: CircleX },
};

/** The words on the page, and the way to them. */
function Quote({ quote, page }: { quote: QuoteOut; page: PageOut | undefined }) {
  const link = safeHttpUrl(quote.link) ?? safeHttpUrl(quote.url);
  const title = page?.title || domainOf(quote.url) || quote.url;
  return (
    <li className="border-l-2 border-line-strong pl-3">
      <p className="font-serif text-[0.9375rem] leading-relaxed wrap-break-word text-fg-muted">“{quote.text}”</p>
      <p className="mt-1 text-sm leading-5">
        {page?.number != null && <span className="font-semibold text-accent tabular-nums">[{page.number}] </span>}
        {link ? (
          <a href={link} target="_blank" rel="noopener noreferrer nofollow" className={textLinkClasses}>
            {title}
            <span className="sr-only"> (opens the page at this sentence in a new tab)</span>
          </a>
        ) : (
          title
        )}
      </p>
      <p className="text-sm leading-5 wrap-break-word text-fg-subtle">{pageFacts(quote.url, page)}</p>
    </li>
  );
}

/** Says when an important statement rests on little. One source is common, so only the other label warns. */
function SupportLabels({ statement: { labels = [], origins = [] } }: { statement: StatementOut }) {
  return (
    <>
      {labels.includes("single_source") && (
        <Badge>{origins[0] ? `One source: ${origins[0]}` : "One source"}</Badge>
      )}
      {labels.includes("forum_or_blog") && <Badge tone="warning">Forum or blog only</Badge>}
    </>
  );
}

interface StatementDetailsProps {
  statement: StatementOut;
  quotes: readonly QuoteOut[];
  pages: ReadonlyMap<string, PageOut>;
}

/** A statement of the report, what the fact-checker said, and the words it rests on. */
export function StatementDetails({ statement, quotes, pages }: StatementDetailsProps) {
  const { color, Icon } = lookup(OUTCOME_STYLE, statement.outcome) ?? OUTCOME_STYLE.unchecked;
  const changed = statement.outcome === "corrected" || statement.outcome === "removed";
  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <p className={cn("flex items-center gap-1.5 text-sm font-semibold", color)}>
          <Icon aria-hidden="true" className="size-4 shrink-0" />
          {outcomeLabel(statement.outcome)}
        </p>
        <SupportLabels statement={statement} />
      </div>
      <p className="mt-1 font-serif leading-relaxed wrap-break-word text-fg">{statement.text}</p>
      {statement.before && (
        <p className="mt-1 text-sm leading-6 wrap-break-word text-fg-muted">First version: “{statement.before}”</p>
      )}
      {changed && statement.problem && (
        <p className="mt-1 text-sm leading-6 wrap-break-word text-fg-muted">{describeProblem(statement.problem)}</p>
      )}
      {quotes.length > 0 && (
        <ul aria-label="Quotes" className="mt-3 space-y-3">
          {quotes.map((quote) => (
            <Quote key={quote.link} quote={quote} page={pages.get(normalizeUrl(quote.url))} />
          ))}
        </ul>
      )}
    </div>
  );
}
