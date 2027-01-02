import { useCallback, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { BarList } from "../components/charts/BarList";
import { DataTable } from "../components/charts/DataTable";
import { RunsChart } from "../components/charts/RunsChart";
import { Empty } from "../components/ui/Empty";
import { Figures, type Figure } from "../components/ui/Figures";
import { FilterButtons } from "../components/ui/FilterButtons";
import { Page } from "../components/ui/Page";
import { PageHeader } from "../components/ui/PageHeader";
import { Resourceful } from "../components/ui/Resourceful";
import { Section } from "../components/ui/Section";
import { buttonClasses, sheetClasses } from "../components/ui/styles";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useResource } from "../hooks/useResource";
import { everyDay } from "../lib/analytics";
import { api } from "../lib/api";
import { serverNow } from "../lib/clock";
import { cn } from "../lib/cn";
import { formatCost, formatDuration, formatNumber } from "../lib/format";
import { describeJobError, outcomeLabel } from "../lib/labels";
import type { AnalyticsOut, StatementOutcome } from "../lib/types";

const PERIODS = [
  { value: "7", label: "7 days" },
  { value: "30", label: "30 days" },
  { value: "90", label: "90 days" },
] as const;
type Period = (typeof PERIODS)[number]["value"];
const OUTCOMES: StatementOutcome[] = ["supported", "corrected", "unchecked", "removed"];

const isPeriod = (value: string | null): value is Period => PERIODS.some((period) => period.value === value);
const percent = (part: number, whole: number) => `${Math.round((part / whole) * 100)}%`;
const sum = (values: Partial<Record<string, number>>) => Object.values(values).reduce<number>((a, b) => a + (b ?? 0), 0);

function runFigures(data: AnalyticsOut): Figure[] {
  const { runs, median_seconds: median, slowest_seconds: slowest, tokens, median_tokens: typical, cost } = data;
  const succeeded = runs.succeeded ?? 0;
  const ended = succeeded + (runs.failed ?? 0);
  const cancelled = (runs.cancelled ?? 0) > 0 ? " not cancelled" : "";
  const figures: Figure[] = [{ label: "Runs", value: formatNumber(sum(runs)) }];
  if (ended > 0) {
    figures.push({ label: "Ended with a report", value: percent(succeeded, ended), note: `${succeeded} of ${ended}${cancelled}` });
  }
  if (median !== null) {
    figures.push({
      label: "Typical duration",
      value: formatDuration(median),
      note: slowest === null ? undefined : `longest ${formatDuration(slowest)}`,
    });
  }
  figures.push({
    label: "Tokens",
    value: formatNumber(tokens),
    note: typical === null ? undefined : `typically ${formatNumber(typical)} a run`,
  });
  if (cost !== null) figures.push({ label: "Estimated cost", value: formatCost(cost), note: "from the operator's prices" });
  return figures;
}

function Sheet({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className={cn(sheetClasses, "p-5")}>
      <h3 className="mb-4 text-base font-bold">{title}</h3>
      {children}
    </section>
  );
}

function Figured({ data, period }: { data: AnalyticsOut; period: number }) {
  const statements = OUTCOMES.map((outcome) => ({ label: outcomeLabel(outcome), value: data.statements[outcome] ?? 0 }));
  const errors = Object.entries(data.errors)
    // A run that the visitor stopped has not failed.
    .filter(([code]) => code !== "cancelled")
    .sort(([, a], [, b]) => b - a)
    .map(([code, value]) => ({ label: describeJobError(code, "").title, value }));
  const priced = data.models.some((model) => model.cost !== null);

  return (
    <div className="space-y-10">
      <Figures label="Runs in this period" figures={runFigures(data)} />

      <Section title="Runs by day">
        <div className={cn(sheetClasses, "p-5")}>
          <RunsChart days={everyDay(data.per_day, period, serverNow())} />
        </div>
      </Section>

      <Section title="Results">
        <div className="grid items-start gap-5 md:grid-cols-2">
          {sum(data.statements) > 0 && (
            <Sheet title="Statements after the fact check">
              <BarList label="Statements after the fact check" bars={statements} />
            </Sheet>
          )}
          {data.pages_read + data.pages_failed > 0 && (
            <Sheet title="Search and reading">
              <BarList
                label="Search and reading"
                bars={[
                  { label: "Web searches", value: data.searches },
                  { label: "Pages read", value: data.pages_read },
                  { label: "Pages cited in a report", value: data.pages_cited },
                  { label: "Pages that could not be read", value: data.pages_failed },
                ]}
              />
            </Sheet>
          )}
          {errors.length > 0 && (
            <Sheet title="Why runs failed">
              <BarList label="Why runs failed" bars={errors} />
            </Sheet>
          )}
        </div>
      </Section>

      {data.agents.length > 0 && (
        <Section title="Agents">
          <DataTable
            caption="Figures by agent"
            columns={["Agent", "Runs", "Stopped", "Typical time", "Model requests", "Tokens", "Share of tokens"]}
            rows={data.agents.map((agent) => ({
              key: agent.stage,
              cells: [
                agent.name,
                formatNumber(agent.runs),
                formatNumber(agent.failed),
                agent.median_seconds === null ? "–" : formatDuration(agent.median_seconds),
                formatNumber(agent.requests),
                formatNumber(agent.tokens),
                data.tokens > 0 ? percent(agent.tokens, data.tokens) : "–",
              ],
            }))}
          />
        </Section>
      )}

      {data.models.length > 0 && (
        <Section title="Models">
          <DataTable
            caption="Figures by model"
            columns={["Model", "Requests", "Failed", "Tokens in", "Tokens out", ...(priced ? ["Estimated cost"] : [])]}
            rows={data.models.map((model) => ({
              key: model.model,
              cells: [
                model.model,
                formatNumber(model.requests),
                formatNumber(model.failed),
                formatNumber(model.prompt_tokens),
                formatNumber(model.completion_tokens),
                ...(priced ? [model.cost === null ? "–" : formatCost(model.cost)] : []),
              ],
            }))}
          />
          {!priced && (
            <p className="mt-3 max-w-[65ch] text-sm leading-6 text-fg-muted">
              Costs are not shown, because the operator of this server has not entered what its models cost.
            </p>
          )}
        </Section>
      )}

      {data.reused > 0 && (
        <p className="text-sm text-fg-muted">
          {data.reused === 1 ? "One more request was" : `${data.reused} more requests were`} answered with a recent
          report. They used no model and are not part of the figures.
        </p>
      )}
    </div>
  );
}

/** Figures of the workspace, counted from the runs that it still holds. */
export default function AnalyticsPage() {
  useDocumentTitle("Analytics");
  const [params, setParams] = useSearchParams();
  const chosen = params.get("days");
  const period: Period = isPeriod(chosen) ? chosen : "30";
  const figures = useResource(
    useCallback((signal: AbortSignal) => api.analytics(Number(period), signal), [period]),
  );

  return (
    <Page>
      <PageHeader title="Analytics">
        Counted from the runs in your workspace. A deleted run is not part of the figures any more.
      </PageHeader>
      <FilterButtons<Period>
        label="Period"
        options={[...PERIODS]}
        value={period}
        onChange={(value) => setParams(value === "30" ? {} : { days: value }, { replace: true })}
      />
      <div className={cn("transition-opacity", figures.loading && figures.data && "opacity-60")}>
        <Resourceful resource={figures} name="the figures">
          {(data) =>
            sum(data.runs) === 0 ? (
              <Empty
                title="No runs in this period"
                actions={
                  <Link to="/research/new" className={buttonClasses("secondary", "sm")}>
                    New research
                  </Link>
                }
              />
            ) : (
              <Figured data={data} period={Number(period)} />
            )
          }
        </Resourceful>
      </div>
    </Page>
  );
}
