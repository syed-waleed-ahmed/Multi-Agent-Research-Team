import { ClipboardCheck, TriangleAlert } from "lucide-react";
import { cn } from "../../lib/cn";
import { countOutcomes } from "../../lib/evidence";
import type { StatementOut } from "../../lib/types";
import { Button } from "../ui/Button";

const statements = (count: number) => `${count} statement${count === 1 ? "" : "s"}`;

/**
 * What the fact-checker found, above the report. It is a model's judgement, so a full
 * result gets no colour of success, and the panel says how to check it.
 */
export function CheckSummary({ checked, onInspect }: { checked: StatementOut[]; onInspect: () => void }) {
  const { supported, corrected, unchecked, removed } = countOutcomes(checked);
  const confirmed = supported + corrected;
  const inReport = confirmed + unchecked;
  const Icon = unchecked > 0 ? TriangleAlert : ClipboardCheck;
  const changes = [
    corrected > 0 ? `${statements(corrected)} ${corrected === 1 ? "was" : "were"} corrected` : null,
    removed > 0 ? `${statements(removed)} ${removed === 1 ? "was" : "were"} removed` : null,
  ].filter(Boolean);

  return (
    <section
      aria-labelledby="check-heading"
      data-testid="check-summary"
      className={cn(
        "max-w-[68ch] rounded-[3px] border-l-4 px-4 py-3.5 text-sm leading-6",
        unchecked > 0 ? "border-warning bg-warning-soft" : "border-line-strong bg-surface-muted",
      )}
    >
      <div className="flex gap-3">
        <Icon
          aria-hidden="true"
          className={cn("mt-0.5 size-5 shrink-0", unchecked > 0 ? "text-warning" : "text-fg-subtle")}
        />
        <div className="min-w-0 flex-1 text-fg-muted">
          <h3 id="check-heading" className="font-semibold text-fg">
            Fact check
          </h3>
          {inReport === 0 ? (
            <p>The report contains no statement with a source.</p>
          ) : (
            <p>
              The fact-checker confirmed{" "}
              <span className="font-semibold text-fg tabular-nums">
                {confirmed} of {statements(inReport)}
              </span>{" "}
              against the pages they cite.
              {unchecked > 0 && ` ${statements(unchecked)} could not be checked and ${unchecked === 1 ? "is" : "are"} marked in the text.`}
              {changes.length > 0 && ` Before that, ${changes.join(" and ")}.`}
            </p>
          )}
          <p className="mt-2">
            A language model does the check and can be wrong. Look for yourself: each number in the text shows the quoted
            sentence and links to its place on the page.
          </p>
          {checked.length > 0 && (
            <Button variant="secondary" size="sm" onClick={onInspect} className="mt-3 print:hidden">
              Statements and quotes
            </Button>
          )}
        </div>
      </div>
    </section>
  );
}
