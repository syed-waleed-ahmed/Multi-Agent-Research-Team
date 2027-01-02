import { Play } from "lucide-react";
import { useCallback, useEffect, useRef, type ReactNode } from "react";
import { Link } from "react-router";
import { ProjectList } from "../components/projects/ProjectList";
import { ErrorNotice } from "../components/research/ErrorNotice";
import { RunItem } from "../components/runs/RunItem";
import { useRunActions } from "../components/runs/useRunActions";
import { useWorkspace } from "../components/shell/workspaceContext";
import { Button } from "../components/ui/Button";
import { Empty } from "../components/ui/Empty";
import { Figures, type Figure } from "../components/ui/Figures";
import { Page } from "../components/ui/Page";
import { PageHeader } from "../components/ui/PageHeader";
import { Resourceful } from "../components/ui/Resourceful";
import { Section } from "../components/ui/Section";
import { buttonClasses, sheetClasses, textLinkClasses } from "../components/ui/styles";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useNow } from "../hooks/useNow";
import { useResource } from "../hooks/useResource";
import { useRuns } from "../hooks/useRuns";
import { api } from "../lib/api";
import { formatDuration, formatNumber } from "../lib/format";
import { needsAttention } from "../lib/runs";
import { isActive, type AnalyticsOut, type RunOut } from "../lib/types";

const DAYS = 30;
const loadMonth = (signal: AbortSignal) => api.analytics(DAYS, signal);

/** The last 30 days in a line; a figure without data is left out. */
function monthFigures({ runs, statements, median_seconds: median, pages_read: pages }: AnalyticsOut): Figure[] {
  const { supported = 0, corrected = 0, unchecked = 0 } = statements;
  const inReports = supported + corrected + unchecked;
  const figures: Figure[] = [
    { label: "Completed", value: runs.succeeded ?? 0 },
    { label: "Failed", value: runs.failed ?? 0 },
  ];
  if (inReports > 0) {
    figures.push({
      label: "Statements confirmed",
      value: `${Math.round(((supported + corrected) / inReports) * 100)}%`,
      note: `${formatNumber(supported + corrected)} of ${formatNumber(inReports)}`,
    });
  }
  if (pages > 0) figures.push({ label: "Pages read", value: formatNumber(pages) });
  if (median !== null) figures.push({ label: "Typical duration", value: formatDuration(median), note: "median" });
  return figures;
}

function Runs({ label, runs, now, action }: {
  label: string;
  runs: readonly RunOut[];
  now: number;
  action?: (run: RunOut) => ReactNode;
}) {
  const { projects } = useWorkspace();
  return (
    <ul aria-label={label} className={`${sheetClasses} divide-y divide-line`}>
      {runs.map((run) => (
        <RunItem key={run.id} run={run} now={now} projects={projects.data ?? []} action={action?.(run)} />
      ))}
    </ul>
  );
}

/** What is going on in the workspace, and what waits for the visitor. */
export default function OverviewPage() {
  useDocumentTitle("Overview");
  const now = useNow(30_000);
  const { projects } = useWorkspace();
  const runs = useRuns({}, 30);
  const month = useResource(loadMonth);
  const refreshRuns = runs.refresh;
  const refreshMonth = month.refresh;
  // The figures change when a run is finished.
  const atWork = runs.data?.runs.filter((run) => isActive(run.status)).length ?? 0;
  const before = useRef(atWork);
  useEffect(() => {
    if (atWork < before.current) refreshMonth();
    before.current = atWork;
  }, [atWork, refreshMonth]);
  const actions = useRunActions(
    useCallback(() => {
      refreshRuns();
      refreshMonth();
    }, [refreshRuns, refreshMonth]),
  );

  return (
    <Page>
      <PageHeader title="Overview" />
      {actions.error && <ErrorNotice error={actions.error} />}
      <Resourceful resource={runs} name="your research">
        {({ runs: all, total }) => {
          if (total === 0) {
            return (
              <Empty
                title="This is your workspace"
                actions={
                  <>
                    <Link to="/research/new" className={buttonClasses("primary")}>
                      Start with a topic
                    </Link>
                    <Link to="/team" className={buttonClasses("secondary")}>
                      Look at the team
                    </Link>
                  </>
                }
              >
                Your runs, the pages they read and your projects are collected here. There is no account: this browser
                holds the key, and you can save it in the settings.
              </Empty>
            );
          }
          const active = all.filter((run) => isActive(run.status));
          const stopped = all.filter(needsAttention);
          const recent = all.filter((run) => !active.includes(run) && !stopped.includes(run)).slice(0, 6);
          const open = projects.data?.filter((project) => !project.archived).slice(0, 4) ?? [];
          return (
            <div className="space-y-10">
              {month.data && (
                <div>
                  <p className="mb-2 flex flex-wrap justify-between gap-x-4 text-sm">
                    <span className="font-semibold">Last {DAYS} days</span>
                    <Link to="/analytics" className={textLinkClasses}>
                      Analytics
                    </Link>
                  </p>
                  <Figures label={`Last ${DAYS} days`} figures={monthFigures(month.data)} />
                </div>
              )}
              {active.length > 0 && (
                <Section title="In progress">
                  <Runs label="In progress" runs={active} now={now} />
                </Section>
              )}
              {stopped.length > 0 && (
                <Section title="Stopped, can be continued">
                  <Runs
                    label="Stopped, can be continued"
                    runs={stopped}
                    now={now}
                    action={(run) => (
                      <Button
                        variant="secondary"
                        size="sm"
                        className="self-start"
                        disabled={actions.busy === run.id}
                        onClick={() => void actions.resume(run.id)}
                      >
                        <Play aria-hidden="true" className="size-4" />
                        Continue
                      </Button>
                    )}
                  />
                </Section>
              )}
              {recent.length > 0 && (
                <Section
                  title="Recent research"
                  aside={
                    <Link to="/research" className={textLinkClasses}>
                      All {total} runs
                    </Link>
                  }
                >
                  <Runs label="Recent research" runs={recent} now={now} />
                </Section>
              )}
              {open.length > 0 && (
                <Section
                  title="Projects"
                  aside={
                    <Link to="/projects" className={textLinkClasses}>
                      All projects
                    </Link>
                  }
                >
                  <ProjectList projects={open} now={now} />
                </Section>
              )}
            </div>
          );
        }}
      </Resourceful>
    </Page>
  );
}
