import { useCallback, useId, useMemo, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { Empty } from "../components/ui/Empty";
import { Page } from "../components/ui/Page";
import { PageHeader } from "../components/ui/PageHeader";
import { Resourceful } from "../components/ui/Resourceful";
import { Section } from "../components/ui/Section";
import { Select } from "../components/ui/Select";
import { buttonClasses, sheetClasses, textLinkClasses } from "../components/ui/styles";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useResource } from "../hooks/useResource";
import { api } from "../lib/api";
import { compareEvidence, type Comparison } from "../lib/compare";
import { countOutcomes } from "../lib/evidence";
import { domainOf, formatDateTime, formatDuration, formatNumber, safeHttpUrl } from "../lib/format";
import { depthLabel, reportStyleLabel, sourceKindLabel } from "../lib/labels";
import type { JobDetail, PageOut, RunOut, StatementOut } from "../lib/types";

const loadFinished = (signal: AbortSignal) => api.runs({ status: ["succeeded"], limit: 100 }, signal);

function RunChoice({ label, value, runs, other, onChange }: {
  label: string;
  value: string;
  runs: readonly RunOut[];
  /** The run on the other side, which cannot be chosen twice. */
  other: string;
  onChange: (id: string) => void;
}) {
  const id = useId();
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="text-sm font-semibold">
        {label}
      </label>
      <Select id={id} value={value} onChange={(event) => onChange(event.target.value)} className="mt-1.5 flex w-full">
        <option value="">Choose a run</option>
        {value && !runs.some((run) => run.id === value) && <option value={value}>A run from a link</option>}
        {runs.map((run) => (
          <option key={run.id} value={run.id} disabled={run.id === other}>
            {run.topic} ({formatDateTime(run.created_at)})
          </option>
        ))}
      </Select>
    </div>
  );
}

/** Rows of the table: what was asked for, then what came of it. */
function facts({ options, result, created_at: created }: JobDetail): Record<string, string> {
  const evidence = result?.evidence;
  const counts = evidence ? countOutcomes(evidence.statements) : null;
  const tokens = result?.token_usage.total_tokens;
  return {
    Started: formatDateTime(created),
    Depth: depthLabel(options.depth),
    "Report style": reportStyleLabel(options.report_style),
    Model: result?.model ?? options.model,
    Instructions: options.instructions ?? "None",
    "Statements confirmed": counts
      ? `${counts.supported + counts.corrected} of ${counts.supported + counts.corrected + counts.unchecked}`
      : "Not checked",
    "Removed by the fact-checker": counts ? String(counts.removed) : "Not checked",
    "Questions left open": evidence
      ? `${evidence.questions.filter((question) => question.gap).length} of ${evidence.questions.length}`
      : "Unknown",
    "Pages cited": evidence ? String(evidence.sources.filter((page) => page.number !== null).length) : "Unknown",
    Duration: result ? formatDuration(result.duration_seconds) : "Unknown",
    Tokens: typeof tokens === "number" && tokens > 0 ? formatNumber(tokens) : "Unknown",
  };
}

function FactsTable({ first, second }: { first: JobDetail; second: JobDetail }) {
  const a = facts(first);
  const b = facts(second);
  const cell = "px-4 py-2.5 align-top wrap-break-word sm:px-5";
  return (
    <div className={`${sheetClasses} overflow-x-auto`}>
      <table className="w-full min-w-136 table-fixed text-left text-sm">
        <thead className="border-b border-line-strong">
          <tr>
            <td className={`${cell} w-44`} />
            {[first, second].map((job, side) => (
              <th key={job.id} scope="col" className={`${cell} font-normal`}>
                <span className="text-fg-muted">{side === 0 ? "First run" : "Second run"}</span>
                <br />
                <Link to={`/research/${job.id}`} className={textLinkClasses}>
                  {job.topic}
                </Link>
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {Object.entries(a).map(([name, value]) => (
            <tr key={name}>
              <th scope="row" className={`${cell} font-medium text-fg-muted`}>
                {name}
              </th>
              {[value, b[name]].map((text, side) => (
                <td key={side} className={`${cell} tabular-nums ${value === b[name] ? "text-fg-muted" : "font-semibold"}`}>
                  {text}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PageLink({ page }: { page: PageOut }) {
  const url = safeHttpUrl(page.url);
  const facts = [domainOf(page.url), page.kind ? sourceKindLabel(page.kind) : null].filter(Boolean).join(", ");
  return (
    <>
      {url ? (
        <a href={url} target="_blank" rel="noopener noreferrer nofollow" className={textLinkClasses}>
          {page.title || url}
          <span className="sr-only"> (opens in a new tab)</span>
        </a>
      ) : (
        <span className="font-medium">{page.title || page.url}</span>
      )}
      <span className="block text-sm text-fg-subtle">{facts}</span>
    </>
  );
}

function Statements({ of, label }: { of: readonly StatementOut[]; label: string }) {
  return (
    <div className="min-w-0">
      <p className="text-sm font-semibold text-fg-muted">{label}</p>
      <ul className="mt-1 space-y-2">
        {of.map((statement, position) => (
          <li key={position} className="font-serif text-[0.9375rem] leading-relaxed wrap-break-word">
            {statement.text}
          </li>
        ))}
      </ul>
    </div>
  );
}

function PageList({ title, pages }: { title: string; pages: readonly PageOut[] }) {
  return (
    <section aria-label={title} className="min-w-0">
      <h3 className="text-base font-bold">
        {title} <span className="font-medium text-fg-subtle tabular-nums">{pages.length}</span>
      </h3>
      {pages.length > 0 && (
        <ul className="mt-2 divide-y divide-line border-y border-line">
          {pages.map((page) => (
            <li key={page.url} className="py-2.5 wrap-break-word">
              <PageLink page={page} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Sources({ comparison }: { comparison: Comparison }): ReactNode {
  const { shared, onlyFirst, onlySecond } = comparison;
  return (
    <>
      <Section title={`Cited in both (${shared.length})`}>
        {shared.length === 0 ? (
          <p className="text-sm text-fg-muted">The reports rest on different pages.</p>
        ) : (
          <ul className={`${sheetClasses} divide-y divide-line`}>
            {shared.map(({ page, first, second }) => (
              <li key={page.url} className="space-y-3 px-4 py-4 sm:px-5">
                <p className="wrap-break-word">
                  <PageLink page={page} />
                </p>
                <div className="grid gap-x-8 gap-y-4 md:grid-cols-2">
                  <Statements of={first} label="The first report says" />
                  <Statements of={second} label="The second report says" />
                </div>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <div className="grid gap-8 md:grid-cols-2">
        <PageList title="Only in the first" pages={onlyFirst} />
        <PageList title="Only in the second" pages={onlySecond} />
      </div>
    </>
  );
}

function Comparing({ first, second }: { first: JobDetail; second: JobDetail }) {
  const a = first.result?.evidence;
  const b = second.result?.evidence;
  const comparison = useMemo(() => (a && b ? compareEvidence(a, b) : null), [a, b]);
  return (
    <>
      <FactsTable first={first} second={second} />
      {comparison ? (
        <Sources comparison={comparison} />
      ) : (
        <p className="max-w-[65ch] text-sm leading-6 text-fg-muted">
          The sources can only be compared if both reports were checked statement by statement. Reports made before
          version 3 were not.
        </p>
      )}
    </>
  );
}

/** Two finished runs side by side. */
export default function ComparePage() {
  useDocumentTitle("Compare runs");
  const [params, setParams] = useSearchParams();
  const a = params.get("a") ?? "";
  const b = params.get("b") ?? "";
  const finished = useResource(loadFinished);
  const pair = useResource(
    useMemo(
      () => (a && b && a !== b ? (signal: AbortSignal) => Promise.all([api.getJob(a, signal), api.getJob(b, signal)]) : null),
      [a, b],
    ),
  );
  const choose = useCallback(
    (side: "a" | "b") => (id: string) =>
      setParams(
        (current) => {
          const next = new URLSearchParams(current);
          if (id) next.set(side, id);
          else next.delete(side);
          return next;
        },
        { replace: true },
      ),
    [setParams],
  );

  return (
    <Page wide>
      <PageHeader title="Compare runs">
        See what two reports rest on, and what each one says about the pages they share.
      </PageHeader>
      <Resourceful resource={finished} name="your finished runs">
        {({ runs }) =>
          runs.length < 2 && !(a && b) ? (
            <Empty
              title="Two finished runs are needed"
              actions={
                <Link to="/research/new" className={buttonClasses("secondary", "sm")}>
                  New research
                </Link>
              }
            >
              Run a topic again with other instructions, another depth or another team, and compare the reports here.
            </Empty>
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              <RunChoice label="First run" value={a} runs={runs} other={b} onChange={choose("a")} />
              <RunChoice label="Second run" value={b} runs={runs} other={a} onChange={choose("b")} />
            </div>
          )
        }
      </Resourceful>
      {a && b && a !== b && (
        <Resourceful resource={pair} name="the runs">
          {([first, second]) => <Comparing first={first} second={second} />}
        </Resourceful>
      )}
    </Page>
  );
}
