import { useMemo, useState } from "react";
import { bySection, countLabels, countOutcomes, findingsById, pagesByUrl } from "../../lib/evidence";
import { formatPublished } from "../../lib/format";
import { outcomeLabel } from "../../lib/labels";
import type { EvidenceOut, StatementOut, StatementOutcome } from "../../lib/types";
import { FilterButtons, type FilterOption } from "../ui/FilterButtons";
import { StatementDetails } from "./Statement";

const OUTCOMES: StatementOutcome[] = ["supported", "corrected", "unchecked", "removed"];

/** How many of the statements that readers take away rest on little. */
function weakSupport(statements: readonly StatementOut[]): string | null {
  const { singleSource, forumOrBlog } = countLabels(statements);
  const parts = [
    singleSource > 0 ? `${singleSource} ${singleSource === 1 ? "statement rests" : "statements rest"} on one source` : null,
    forumOrBlog > 0 ? `${forumOrBlog} only on forums or blogs` : null,
  ].filter(Boolean);
  return parts.length > 0 ? `In the summary and the key findings, ${parts.join(", ")}.` : null;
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
          const findings = evidence.findings.filter((finding) => finding.question === position);
          const earlier = question.asked_on ? 0 : findings.filter((finding) => finding.found_on).length;
          const found = findings.length - earlier;
          return (
            <li key={question.text} className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-3 py-3">
              <span className="font-bold text-accent tabular-nums">{position + 1}</span>
              <div className="min-w-0 text-sm leading-6">
                <p className="text-base font-semibold wrap-break-word text-fg">{question.text}</p>
                <p className="wrap-break-word text-fg-muted">
                  {question.asked_by && `${question.asked_by}: `}
                  {found} {found === 1 ? "finding" : "findings"} from the search “{question.query}”
                  {question.asked_on
                    ? `, asked in the earlier run of ${formatPublished(question.asked_on)}`
                    : earlier > 0 && `, and ${earlier} from earlier runs`}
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
  const [only, setOnly] = useState<StatementOutcome | "all">("all");
  const counts = useMemo(() => countOutcomes(evidence.statements), [evidence.statements]);
  const findings = useMemo(() => findingsById(evidence), [evidence]);
  const pages = useMemo(() => pagesByUrl(evidence), [evidence]);
  const shown =
    only === "all" ? evidence.statements : evidence.statements.filter((statement) => statement.outcome === only);
  const weak = weakSupport(evidence.statements);
  const filters: FilterOption<StatementOutcome | "all">[] = [
    { value: "all", label: "All", count: evidence.statements.length },
    ...OUTCOMES.filter((outcome) => counts[outcome] > 0).map((outcome) => ({
      value: outcome,
      label: outcomeLabel(outcome),
      count: counts[outcome],
    })),
  ];

  return (
    <div className="max-w-[72ch] space-y-8">
      <section aria-labelledby="statements-heading">
        <h3 id="statements-heading" className="text-base font-bold">
          Statements
        </h3>
        <p className="mt-1 text-sm leading-6 text-pretty text-fg-muted">
          Each statement of the report with the sentences it rests on, copied from the page. Statements that did not
          hold are listed too.
        </p>
        {weak && <p className="mt-1 text-sm leading-6 text-pretty text-fg-muted">{weak}</p>}
        {filters.length > 2 && (
          <div className="mt-3">
            <FilterButtons label="Show statements" options={filters} value={only} onChange={setOnly} />
          </div>
        )}
        {bySection(shown).map(({ section, statements }, index) => (
          <section key={`${section}-${index}`} aria-label={section || "Report"} className="mt-5">
            <h4 className="border-b border-line pb-2 text-sm font-semibold text-fg-muted">{section || "Report"}</h4>
            <ul className="divide-y divide-line">
              {statements.map((statement, position) => (
                <li key={`${statement.text}-${position}`} data-outcome={statement.outcome} className="py-4">
                  <StatementDetails
                    statement={statement}
                    quotes={statement.findings.flatMap((id) => findings.get(id)?.quotes ?? [])}
                    pages={pages}
                  />
                </li>
              ))}
            </ul>
          </section>
        ))}
      </section>
      <Questions evidence={evidence} />
    </div>
  );
}
