import { useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { indexStatements } from "../../lib/citations";
import { findingsById, pagesByUrl, quotesByLink } from "../../lib/evidence";
import type { EvidenceOut } from "../../lib/types";
import { CheckSummary } from "./CheckSummary";
import { EvidenceInspector } from "./EvidenceInspector";
import { Markdown } from "./Markdown";
import { ReportGrid, SourceMargin } from "./SourceMargin";

interface CheckedReportProps {
  markdown: string;
  evidence: EvidenceOut;
  /** Go to the list of all statements. */
  onShowAll: () => void;
}

/** A report whose statements were checked; each number shows what it stands for. */
export function CheckedReport({ markdown, evidence, onShowAll }: CheckedReportProps) {
  const [open, setOpen] = useState<{ statement: number; href: string } | null>(null);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const index = useMemo(() => indexStatements(evidence), [evidence]);
  const findings = useMemo(() => findingsById(evidence), [evidence]);
  const pages = useMemo(() => pagesByUrl(evidence), [evidence]);
  const quotes = useMemo(() => quotesByLink(evidence), [evidence]);
  const cited = useMemo(
    () =>
      evidence.sources
        .flatMap((page) => (page.number === null ? [] : [{ ...page, number: page.number }]))
        .sort((a, b) => a.number - b.number),
    [evidence],
  );
  const sourceUrls = useMemo(() => cited.map((page) => page.url), [cited]);
  const statement = open ? (evidence.statements[open.statement] ?? null) : null;

  const citations = useMemo(
    () => ({
      index,
      open,
      onOpen: (position: number, href: string, button: HTMLButtonElement) => {
        trigger.current = button;
        setOpen({ statement: position, href });
      },
    }),
    [index, open],
  );
  const close = () => {
    setOpen(null);
    trigger.current?.focus({ preventScroll: true });
  };
  // An open sheet would keep the page behind it blocked, so it has to be gone before the tab changes.
  const showAll = () => {
    flushSync(() => setOpen(null));
    onShowAll();
  };

  return (
    <div className="space-y-8">
      <CheckSummary checked={evidence.statements} onInspect={showAll} />
      <ReportGrid evidence={statement !== null}>
        <article aria-label="Report" className="min-w-0">
          <Markdown sourceUrls={sourceUrls} quotes={quotes} citations={citations}>
            {markdown}
          </Markdown>
        </article>
        {!statement && <SourceMargin sources={cited} />}
        <EvidenceInspector
          evidence={evidence}
          statement={statement}
          quotes={statement?.findings.flatMap((id) => findings.get(id)?.quotes ?? []) ?? []}
          pages={pages}
          onClose={close}
          onShowAll={showAll}
        />
      </ReportGrid>
    </div>
  );
}
