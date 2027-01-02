import { useCallback, useMemo, useState } from "react";
import { quotesByLink } from "../../lib/evidence";
import { domainOf, formatDateTime, formatDuration, formatNumber, normalizeUrl, safeHttpUrl } from "../../lib/format";
import type { EvidenceOut, ResultOut } from "../../lib/types";
import { Alert } from "../ui/Alert";
import { Tabs, type TabItem } from "../ui/Tabs";
import { sheetClasses } from "../ui/styles";
import { CheckSummary } from "./CheckSummary";
import { CitationPanel } from "./CitationPanel";
import { EvidenceList } from "./EvidenceList";
import { Markdown } from "./Markdown";
import { PagesList } from "./PagesList";
import { ResultActions } from "./ResultActions";
import { SourcesList } from "./SourcesList";

interface ResultsViewProps {
  result: ResultOut;
  jobId: string;
  /** The server stores results on an ephemeral disk. */
  ephemeral: boolean;
}

function totalTokens(usage: Record<string, unknown>): number | null {
  const value = usage.total_tokens;
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : null;
}

interface MarginSource {
  number: number;
  url: string;
  title: string;
}

/**
 * The cited pages beside the report on wide screens, with the numbers of the text, so a
 * reader can place a source without leaving the sentence. The Sources tab holds the detail.
 */
function SourceMargin({ sources }: { sources: readonly MarginSource[] }) {
  if (sources.length === 0) return null;
  return (
    <aside
      aria-labelledby="margin-sources-heading"
      className="hidden self-start border-l border-line pl-5 xl:sticky xl:top-24 xl:block print:hidden"
    >
      <h3 id="margin-sources-heading" className="text-sm font-semibold">
        Cited sources
      </h3>
      <ol className="mt-3 space-y-3 text-sm">
        {sources.map((source) => {
          const url = safeHttpUrl(source.url);
          const domain = domainOf(source.url);
          return (
            <li key={source.number} className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-1.5">
              <span className="leading-5 font-bold text-accent tabular-nums">{source.number}</span>
              <div className="min-w-0 leading-5">
                {url ? (
                  <a
                    href={url}
                    target="_blank"
                    rel="noopener noreferrer nofollow"
                    className="font-medium wrap-break-word text-fg underline decoration-transparent underline-offset-2 hover:decoration-accent-solid"
                  >
                    {source.title || domain || source.url}
                    <span className="sr-only"> (opens in a new tab)</span>
                  </a>
                ) : (
                  <span className="font-medium wrap-break-word">{source.title || source.url}</span>
                )}
                {domain && <p className="mt-0.5 wrap-break-word text-fg-subtle">{domain}</p>}
              </div>
            </li>
          );
        })}
      </ol>
    </aside>
  );
}

const reportGrid = "grid gap-10 xl:grid-cols-[minmax(0,1fr)_13rem]";
const printedSources = "print:mt-10 print:border-t print:border-line print:pt-6";

/** A tab for a text that not every run has. */
function textTab(id: string, label: string, text: string, sourceUrls?: readonly string[]): TabItem[] {
  return text.trim() ? [{ id, label, content: <Markdown sourceUrls={sourceUrls}>{text}</Markdown> }] : [];
}

/** The tabs of a report whose statements were checked. */
function checkedTabs(result: ResultOut, evidence: EvidenceOut, openEvidence: () => void): TabItem[] {
  const cited = evidence.sources
    .flatMap((page) => (page.number === null ? [] : [{ ...page, number: page.number }]))
    .sort((a, b) => a.number - b.number);
  return [
    {
      id: "report",
      label: "Report",
      printable: true,
      content: (
        <div className="space-y-8">
          <CheckSummary checked={evidence.statements} onInspect={openEvidence} />
          <div className={reportGrid}>
            <article aria-label="Report" className="min-w-0">
              <Markdown sourceUrls={cited.map((page) => page.url)} quotes={quotesByLink(evidence)}>
                {result.report_markdown}
              </Markdown>
            </article>
            <SourceMargin sources={cited} />
          </div>
        </div>
      ),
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
function uncheckedTabs(result: ResultOut): TabItem[] {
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
          <div className={reportGrid}>
            <article aria-label="Report" className="min-w-0">
              <Markdown unverifiedUrls={unmatched} sourceUrls={sourceUrls}>
                {result.report_markdown}
              </Markdown>
            </article>
            <SourceMargin sources={cited} />
          </div>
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
export default function ResultsView({ result, jobId, ephemeral }: ResultsViewProps) {
  const [tab, setTab] = useState("report");
  const tokens = totalTokens(result.token_usage);
  // The button sits in another tab, so the focus moves along with the reader.
  const showEvidence = useCallback(() => {
    setTab("evidence");
    document.getElementById("result-tab-evidence")?.focus();
  }, []);
  const { evidence } = result;
  const items = useMemo(
    () => (evidence ? checkedTabs(result, evidence, showEvidence) : uncheckedTabs(result)),
    [result, evidence, showEvidence],
  );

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
            <div className="flex gap-1.5">
              <dt>Model</dt>
              <dd className="font-semibold text-fg">
                {result.model} via {result.provider}
              </dd>
            </div>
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
        <ResultActions jobId={jobId} reportMarkdown={result.report_markdown} />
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
