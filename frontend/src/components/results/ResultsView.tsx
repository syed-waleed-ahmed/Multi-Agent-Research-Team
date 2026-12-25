import { useMemo, useState } from "react";
import { domainOf, formatDateTime, formatDuration, formatNumber, normalizeUrl, safeHttpUrl } from "../../lib/format";
import type { ResultOut, SourceOut } from "../../lib/types";
import { Alert } from "../ui/Alert";
import { Tabs, type TabItem } from "../ui/Tabs";
import { sheetClasses } from "../ui/styles";
import { CitationPanel } from "./CitationPanel";
import { Markdown } from "./Markdown";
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

function EmptyOutput({ label }: { label: string }) {
  return <p className="text-sm text-fg-muted">{label}</p>;
}

/**
 * The retrieved sources beside the report on wide screens, numbered like the
 * markers after the report's links, so a reader can check a claim without
 * leaving the text. The Sources tab holds the full detail.
 */
function SourceMargin({ sources, citedUrls }: { sources: SourceOut[]; citedUrls: readonly string[] }) {
  if (sources.length === 0) return null;
  const cited = new Set(citedUrls.map(normalizeUrl));
  return (
    <aside
      aria-labelledby="margin-sources-heading"
      className="hidden self-start border-l border-line pl-5 xl:sticky xl:top-24 xl:block print:hidden"
    >
      <h3 id="margin-sources-heading" className="text-sm font-semibold">
        Retrieved sources
      </h3>
      <ol className="mt-3 space-y-3 text-sm">
        {sources.map((source, index) => {
          const url = safeHttpUrl(source.url);
          const domain = domainOf(source.url);
          return (
            <li key={`${source.url}-${index}`} className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-1.5">
              <span className="leading-5 font-bold text-accent tabular-nums">{index + 1}</span>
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
                <p className="mt-0.5 wrap-break-word text-fg-subtle">
                  {domain}
                  {cited.has(normalizeUrl(source.url)) ? (domain ? ", cited" : "Cited") : ""}
                </p>
              </div>
            </li>
          );
        })}
      </ol>
    </aside>
  );
}

/** The finished report and everything behind it. Default export for lazy loading. */
export default function ResultsView({ result, jobId, ephemeral }: ResultsViewProps) {
  const [tab, setTab] = useState("report");
  const tokens = totalTokens(result.token_usage);
  const sourceUrls = useMemo(() => result.sources.map((source) => source.url), [result.sources]);

  const items: TabItem[] = [
    {
      id: "report",
      label: "Report",
      printable: true,
      content: (
        <div className="space-y-8">
          <CitationPanel check={result.citation_check} />
          <div className="grid gap-10 xl:grid-cols-[minmax(0,1fr)_13rem]">
            <article aria-label="Report" className="min-w-0">
              <Markdown unverifiedUrls={result.citation_check.unmatched} sourceUrls={sourceUrls}>
                {result.report_markdown}
              </Markdown>
            </article>
            <SourceMargin sources={result.sources} citedUrls={result.citation_check.matched} />
          </div>
        </div>
      ),
    },
    {
      id: "sources",
      label: `Sources (${result.sources.length})`,
      printable: true,
      content: (
        <div className="space-y-6 print:mt-10 print:border-t print:border-line print:pt-6">
          <SourcesList
            sources={result.sources}
            citedUrls={result.citation_check.matched}
            queries={result.search_queries}
          />
        </div>
      ),
    },
    {
      id: "notes",
      label: "Research notes",
      content: result.research_notes.trim() ? (
        <Markdown sourceUrls={sourceUrls}>{result.research_notes}</Markdown>
      ) : (
        <EmptyOutput label="The Research Agent produced no separate notes." />
      ),
    },
    {
      id: "code",
      label: "Code examples",
      content: result.code_examples.trim() ? (
        <Markdown>{result.code_examples}</Markdown>
      ) : (
        <EmptyOutput label="The Coding Agent produced no code examples." />
      ),
    },
    {
      id: "methodology",
      label: "Methodology",
      content: <Markdown>{result.methodology_markdown}</Markdown>,
    },
  ];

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
