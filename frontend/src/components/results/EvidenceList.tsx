import { CircleCheck, CircleHelp, CircleX, Pencil, type LucideIcon } from "lucide-react";
import { useMemo, useState } from "react";
import { cn } from "../../lib/cn";
import { bySection, countOutcomes, describeProblem, findingsById, pagesByUrl } from "../../lib/evidence";
import { domainOf, normalizeUrl, safeHttpUrl } from "../../lib/format";
import { lookup, outcomeLabel } from "../../lib/labels";
import type { EvidenceOut, PageOut, QuoteOut, StatementOut, StatementOutcome } from "../../lib/types";
import { textLinkClasses } from "../ui/styles";

const OUTCOME_STYLE: Record<StatementOutcome, { color: string; Icon: LucideIcon }> = {
  supported: { color: "text-success", Icon: CircleCheck },
  corrected: { color: "text-accent", Icon: Pencil },
  unchecked: { color: "text-warning", Icon: CircleHelp },
  removed: { color: "text-danger", Icon: CircleX },
};
const OUTCOMES = Object.keys(OUTCOME_STYLE) as StatementOutcome[];

/** The words on the page, and the way to them. */
function Quote({ quote, page }: { quote: QuoteOut; page: PageOut | undefined }) {
  const link = safeHttpUrl(quote.link) ?? safeHttpUrl(quote.url);
  const title = page?.title || domainOf(quote.url) || quote.url;
  return (
    <li className="border-l-2 border-line-strong pl-3">
      <p className="font-serif text-[0.9375rem] leading-relaxed wrap-break-word text-fg-muted">“{quote.text}”</p>
      <p className="mt-0.5 text-sm text-fg-subtle">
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
    </li>
  );
}

function StatementItem({ statement, quotes, pages }: {
  statement: StatementOut;
  quotes: QuoteOut[];
  pages: ReadonlyMap<string, PageOut>;
}) {
  const { color, Icon } = lookup(OUTCOME_STYLE, statement.outcome) ?? OUTCOME_STYLE.unchecked;
  const changed = statement.outcome === "corrected" || statement.outcome === "removed";
  return (
    <li data-outcome={statement.outcome} className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-3 py-4">
      <Icon aria-hidden="true" className={cn("mt-1 size-4.5", color)} />
      <div className="min-w-0">
        <p className="font-serif leading-relaxed wrap-break-word text-fg">{statement.text}</p>
        <p className={cn("mt-0.5 text-sm font-semibold", color)}>{outcomeLabel(statement.outcome)}</p>
        {statement.before && (
          <p className="mt-1 text-sm leading-6 wrap-break-word text-fg-muted">First version: “{statement.before}”</p>
        )}
        {changed && statement.problem && (
          <p className="mt-1 text-sm leading-6 wrap-break-word text-fg-muted">{describeProblem(statement.problem)}</p>
        )}
        {quotes.length > 0 && (
          <ul aria-label="Quotes" className="mt-2.5 space-y-2.5">
            {quotes.map((quote) => (
              <Quote key={quote.link} quote={quote} page={pages.get(normalizeUrl(quote.url))} />
            ))}
          </ul>
        )}
      </div>
    </li>
  );
}

/** What was asked, how much was found for it, and what stays open. */
function Questions({ evidence }: { evidence: EvidenceOut }) {
  return (
    <section aria-labelledby="questions-heading">
      <h3 id="questions-heading" className="text-base font-bold">
        Questions
      </h3>
      <ol className="mt-2 divide-y divide-line border-y border-line">
        {evidence.questions.map((question, position) => {
          const found = evidence.findings.filter((finding) => finding.question === position).length;
          return (
            <li key={question.text} className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-3 py-3">
              <span className="font-bold text-accent tabular-nums">{position + 1}</span>
              <div className="min-w-0 text-sm leading-6">
                <p className="text-base font-semibold wrap-break-word text-fg">{question.text}</p>
                <p className="wrap-break-word text-fg-muted">
                  {found} {found === 1 ? "finding" : "findings"} from the search “{question.query}”
                </p>
                {question.gap && (
                  <p className="wrap-break-word text-fg-muted">
                    <span className="font-semibold text-warning">Not answered by the pages:</span> {question.gap}
                  </p>
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

/** Every checked statement with the sentences it rests on. */
export function EvidenceList({ evidence }: { evidence: EvidenceOut }) {
  const [only, setOnly] = useState<StatementOutcome | null>(null);
  const counts = useMemo(() => countOutcomes(evidence.statements), [evidence.statements]);
  const findings = useMemo(() => findingsById(evidence), [evidence]);
  const pages = useMemo(() => pagesByUrl(evidence), [evidence]);
  const shown = only ? evidence.statements.filter((statement) => statement.outcome === only) : evidence.statements;
  const filters: [outcome: StatementOutcome | null, label: string, count: number][] = [
    [null, "All", evidence.statements.length],
    ...OUTCOMES.filter((outcome) => counts[outcome] > 0).map(
      (outcome) => [outcome, outcomeLabel(outcome), counts[outcome]] as [StatementOutcome, string, number],
    ),
  ];

  return (
    <div className="max-w-[72ch] space-y-8">
      <section aria-labelledby="statements-heading">
        <h3 id="statements-heading" className="text-base font-bold">
          Statements
        </h3>
        <p className="mt-1 text-sm leading-6 text-fg-muted">
          Each statement of the report with the sentences it rests on, copied from the page. Statements that did not
          hold are listed too.
        </p>
        {filters.length > 2 && (
          <div role="group" aria-label="Show statements" className="mt-3 flex flex-wrap gap-2">
            {filters.map(([outcome, label, count]) => (
              <button
                key={label}
                type="button"
                aria-pressed={only === outcome}
                onClick={() => setOnly(outcome)}
                className={cn(
                  "rounded-[5px] border px-3 py-1.5 text-sm font-semibold transition-colors",
                  only === outcome
                    ? "border-accent-line bg-accent-soft text-accent-soft-fg"
                    : "border-line-strong bg-surface text-fg-muted hover:bg-surface-muted hover:text-fg",
                )}
              >
                {label} <span className="font-medium tabular-nums">{count}</span>
              </button>
            ))}
          </div>
        )}
        {bySection(shown).map(({ section, statements }, index) => (
          <section key={`${section}-${index}`} aria-label={section || "Report"} className="mt-5">
            <h4 className="border-b border-line pb-2 text-sm font-semibold text-fg-muted">{section || "Report"}</h4>
            <ul className="divide-y divide-line">
              {statements.map((statement, position) => (
                <StatementItem
                  key={`${statement.text}-${position}`}
                  statement={statement}
                  quotes={statement.findings.flatMap((id) => findings.get(id)?.quotes ?? [])}
                  pages={pages}
                />
              ))}
            </ul>
          </section>
        ))}
      </section>
      <Questions evidence={evidence} />
    </div>
  );
}
