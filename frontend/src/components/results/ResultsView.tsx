import { useCallback, useMemo, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { formatDateTime, formatDuration, formatNumber, normalizeUrl } from "../../lib/format";
import { withoutTitle } from "../../lib/report";
import type { EvidenceOut, JobOut, ResultOut } from "../../lib/types";
import { Alert } from "../ui/Alert";
import { Tabs, type TabItem } from "../ui/Tabs";
import { sheetClasses } from "../ui/styles";
import { CheckedReport } from "./CheckedReport";
import { CitationPanel } from "./CitationPanel";
import { EvidenceList } from "./EvidenceList";
import { Markdown } from "./Markdown";
import { PagesList } from "./PagesList";
import { ResultActions } from "./ResultActions";
import { ReportGrid, SourceMargin } from "./SourceMargin";
import { SourcesList } from "./SourcesList";

interface ResultsViewProps {
  result: ResultOut;
  job: Pick<JobOut, "id" | "topic" | "options">;
  /** The server stores results on an ephemeral disk. */
  ephemeral: boolean;
  /** What each agent did, for a tab of its own. */
  agents: ReactNode;
}

function totalTokens(usage: Record<string, unknown>): number | null {
  const value = usage.total_tokens;
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : null;
}

const printedSources = "print:mt-10 print:border-t print:border-line print:pt-6";

/** A tab for a text that not every run has. */
function textTab(id: string, label: string, text: string, sourceUrls?: readonly string[]): TabItem[] {
  return text.trim() ? [{ id, label, content: <Markdown sourceUrls={sourceUrls}>{text}</Markdown> }] : [];
}

/** The tabs of a report whose statements were checked. */
function checkedTabs(result: ResultOut, report: string, evidence: EvidenceOut, openEvidence: () => void): TabItem[] {
  return [
    {
      id: "report",
      label: "Report",
      printable: true,
      content: <CheckedReport markdown={report} evidence={evidence} onShowAll={openEvidence} />,
    },
    {
      id: "evidence",
      label: `Evidence (${evidence.statements.length})`,
      content: <EvidenceList evidence={evidence} />,
    },
    {
      id: "sources",
      label: `Sources (${evidence.sources.length})`,
      printable: true,
      content: (
        <div className={printedSources}>
          <PagesList pages={evidence.sources} queries={result.search_queries} />
        </div>
      ),
    },
    { id: "methodology", label: "Methodology", content: <Markdown>{result.methodology_markdown}</Markdown> },
  ];
}

/** The tabs of a report made before version 3: its links were checked, its statements were not. */
function uncheckedTabs(result: ResultOut, report: string): TabItem[] {
  const { matched, unmatched } = result.citation_check;
  const citedUrls = new Set(matched.map(normalizeUrl));
  const sourceUrls = result.sources.map((source) => source.url);
  const cited = result.sources
    .map((source, index) => ({ ...source, number: index + 1 }))
    .filter((source) => citedUrls.has(normalizeUrl(source.url)));
  return [
    {
      id: "report",
      label: "Report",
      printable: true,
      content: (
        <div className="space-y-8">
          <CitationPanel check={result.citation_check} />
          <ReportGrid>
            <article aria-label="Report" className="min-w-0">
              <Markdown unverifiedUrls={unmatched} sourceUrls={sourceUrls}>
                {report}
              </Markdown>
            </article>
            <SourceMargin sources={cited} />
          </ReportGrid>
        </div>
      ),
    },
    {
      id: "sources",
      label: `Sources (${result.sources.length})`,
      printable: true,
      content: (
        <div className={printedSources}>
          <SourcesList sources={result.sources} citedUrls={matched} queries={result.search_queries} />
        </div>
      ),
    },
    ...textTab("notes", "Research notes", result.research_notes, sourceUrls),
    ...textTab("code", "Code examples", result.code_examples),
    { id: "methodology", label: "Methodology", content: <Markdown>{result.methodology_markdown}</Markdown> },
  ];
}

/** The finished report and everything behind it. Default export for lazy loading. */
export default function ResultsView({ result, job, ephemeral, agents }: ResultsViewProps) {
  const [tab, setTab] = useState("report");
  const tokens = totalTokens(result.token_usage);
  // The button sits in another tab, so the focus moves along with the reader.
  const showEvidence = useCallback(() => {
    flushSync(() => setTab("evidence"));
    const button = document.getElementById("result-tab-evidence");
    button?.focus();
    button?.scrollIntoView({ block: "nearest" });
  }, []);
  const { evidence } = result;
  const resultTabs = useMemo(() => {
    const report = withoutTitle(result.report_markdown, job.topic);
    return evidence ? checkedTabs(result, report, evidence, showEvidence) : uncheckedTabs(result, report);
  }, [result, job.topic, evidence, showEvidence]);
  const items = [...resultTabs, { id: "agents", label: "Agents", content: agents }];

  return (
    <section
      aria-labelledby="results-heading"
      className={`${sheetClasses} p-4 sm:p-6 print:border-0 print:p-0`}
    >
      <div className="space-y-4 print:hidden">
        <div>
          <h2 id="results-heading" className="text-lg font-bold">
            Results
          </h2>
          <dl className="mt-1 flex flex-wrap gap-x-5 gap-y-1 text-sm text-fg-muted">
            {/* Another model steps in when the chosen one is not available. */}
            {result.model !== job.options.model && (
              <div className="flex gap-1.5">
                <dt>Model</dt>
                <dd className="font-semibold text-fg">
                  {result.model} via {result.provider}
                </dd>
              </div>
            )}
            <div className="flex gap-1.5">
              <dt>Duration</dt>
              <dd className="font-semibold text-fg tabular-nums">{formatDuration(result.duration_seconds)}</dd>
            </div>
            {tokens !== null && (
              <div className="flex gap-1.5">
                <dt>Tokens</dt>
                <dd className="font-semibold text-fg tabular-nums">{formatNumber(tokens)}</dd>
              </div>
            )}
          </dl>
        </div>
        <ResultActions jobId={job.id} reportMarkdown={result.report_markdown} />
      </div>

      <p className="mb-6 hidden text-xs text-fg-muted print:block">
        Generated {formatDateTime(result.created_at)} by the Multi-Agent Research Team ({result.model} via{" "}
        {result.provider}). AI-generated content; verify important facts before relying on them.
      </p>

      {(result.truncated || ephemeral) && (
        <div className="mt-4 space-y-2 print:hidden">
          {result.truncated && (
            <Alert tone="warning" title="This report was truncated">
              It exceeded the maximum report length on this server, so the end is cut off.
            </Alert>
          )}
          {ephemeral && (
            <p className="text-sm text-fg-subtle" data-testid="ephemeral-notice">
              Results on this instance may be cleared when the server restarts — download them to keep a copy.
            </p>
          )}
        </div>
      )}

      <div className="mt-6 print:mt-0">
        <Tabs items={items} activeId={tab} onChange={setTab} label="Result sections" idPrefix="result" />
      </div>
    </section>
  );
}
