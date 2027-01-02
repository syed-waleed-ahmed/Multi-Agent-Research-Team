import { X } from "lucide-react";
import { useEffect, useEffectEvent, useRef } from "react";
import { useMediaQuery } from "../../hooks/useMediaQuery";
import type { EvidenceOut, PageOut, QuoteOut, StatementOut } from "../../lib/types";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { buttonClasses } from "../ui/styles";
import { StatementDetails } from "./Statement";

interface EvidenceInspectorProps {
  evidence: EvidenceOut;
  /** The statement whose citation is open; null while nothing is. */
  statement: StatementOut | null;
  quotes: readonly QuoteOut[];
  pages: ReadonlyMap<string, PageOut>;
  onClose: () => void;
  /** Go to the list of all statements. */
  onShowAll: () => void;
}

/** The questions that the findings of a statement were found for; a finding of the fact check has none. */
function originOf(evidence: EvidenceOut, statement: StatementOut): { questions: string[]; factCheck: boolean } {
  const positions = evidence.findings
    .filter((finding) => statement.findings.includes(finding.id))
    .map((finding) => finding.question);
  return {
    questions: [...new Set(positions)].flatMap((position) =>
      position === null ? [] : (evidence.questions[position]?.text ?? []),
    ),
    factCheck: positions.includes(null),
  };
}

function Details({ evidence, statement, quotes, pages, onShowAll }: EvidenceInspectorProps & { statement: StatementOut }) {
  const { questions, factCheck } = originOf(evidence, statement);
  return (
    <div className="space-y-5">
      <StatementDetails statement={statement} quotes={quotes} pages={pages} />
      {questions.length > 0 && (
        <div className="text-sm leading-6">
          <p className="font-semibold">{questions.length === 1 ? "Found for the question" : "Found for the questions"}</p>
          {questions.map((question) => (
            <p key={question} className="wrap-break-word text-fg-muted">
              {question}
            </p>
          ))}
        </div>
      )}
      {factCheck && <p className="text-sm leading-6 text-fg-muted">The Fact-checker found this quote while it corrected the statement.</p>}
      <Button variant="secondary" size="sm" onClick={onShowAll}>
        All statements
      </Button>
    </div>
  );
}

/** What a number in the report stands for: beside it on wide screens, else as a sheet. */
export function EvidenceInspector(props: EvidenceInspectorProps) {
  const { statement, onClose } = props;
  const wide = useMediaQuery("(min-width: 80rem)");
  const headingRef = useRef<HTMLHeadingElement>(null);

  // The reader asked for it, so a keyboard and a screen reader go along.
  useEffect(() => {
    if (wide && statement) headingRef.current?.focus({ preventScroll: true });
  }, [wide, statement]);

  const isOpen = wide && statement !== null;
  const close = useEffectEvent(onClose);
  useEffect(() => {
    if (!isOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOpen]);

  if (!wide) {
    return (
      <Dialog open={statement !== null} onClose={onClose} title="Evidence" place="bottom">
        {statement && <Details {...props} statement={statement} />}
      </Dialog>
    );
  }
  if (!statement) return null;
  return (
    <section
      aria-labelledby="inspector-heading"
      data-testid="evidence-inspector"
      className="max-h-[calc(100dvh-3rem)] self-start overflow-y-auto border-l-[3px] border-accent-solid pl-5 xl:sticky xl:top-6 print:hidden"
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 ref={headingRef} id="inspector-heading" tabIndex={-1} className="text-base font-bold focus:outline-none">
          Evidence
        </h3>
        <button type="button" aria-label="Close" onClick={onClose} className={buttonClasses("ghost", "icon")}>
          <X aria-hidden="true" className="size-4" />
        </button>
      </div>
      <Details {...props} statement={statement} />
    </section>
  );
}
