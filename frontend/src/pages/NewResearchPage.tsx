import { useCallback, useEffect, useMemo, useRef } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router";
import { ResearchForm } from "../components/research/ResearchForm";
import { useWorkspace } from "../components/shell/workspaceContext";
import { Page } from "../components/ui/Page";
import { PageHeader } from "../components/ui/PageHeader";
import { Resourceful } from "../components/ui/Resourceful";
import { sheetClasses } from "../components/ui/styles";
import { useMeta } from "../hooks/metaContext";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useResource } from "../hooks/useResource";
import { useStartResearch } from "../hooks/useStartResearch";
import { api } from "../lib/api";
import { cn } from "../lib/cn";
import {
  EMPTY_DRAFT,
  continuing,
  draftStore,
  fromRun,
  inProject,
  teamDifferences,
  type ResearchDraft,
} from "../lib/draft";
import { MIN_TOPIC_CHARS } from "../lib/types";

interface Arrival {
  topic?: unknown;
  /** The visitor has already said "start", on the landing page. */
  autoStart?: unknown;
}

export default function NewResearchPage() {
  const { meta } = useMeta();
  const { projects, usage } = useWorkspace();
  const starter = useStartResearch();
  const navigate = useNavigate();
  const location = useLocation();
  const { pathname, search, key } = location;
  const [params] = useSearchParams();
  const continuedId = params.get("continue");
  const title = continuedId ? "Ask further questions" : "New research";
  useDocumentTitle(title);

  let intro = "Describe what you want to know. Once the run has started, you can watch every step.";
  if (continuedId) {
    intro =
      "The new run keeps what the earlier one found, researches your questions, and writes one report from both. The earlier report stays as it is.";
  } else if (params.has("from")) {
    intro = "The settings of the earlier run are filled in. Change what you want before you start.";
  }

  const savedTeam = useResource(api.team);
  const runId = continuedId ?? params.get("from");
  const projectId = params.get("project");
  const loadRun = useMemo(() => (runId ? (signal: AbortSignal) => api.getJob(runId, signal) : null), [runId]);
  const run = useResource(loadRun);

  const arrival = (location.state ?? null) as Arrival | null;
  const topic = typeof arrival?.topic === "string" ? arrival.topic.trim() : "";
  const autoStart = arrival?.autoStart === true && topic.length >= MIN_TOPIC_CHARS;

  // "Start research" on the landing page starts at once, with the saved team.
  const started = useRef(false);
  const { start } = starter;
  const team = savedTeam.data;
  useEffect(() => {
    if (!autoStart || !team || started.current) return;
    started.current = true;
    // Without the flag, a reload or going back cannot start it twice.
    void navigate(pathname, { replace: true, state: { topic } });
    void start({
      topic,
      depth: "standard",
      report_style: "technical_report",
      team: teamDifferences(team).length > 0 ? team : null,
    });
  }, [autoStart, navigate, pathname, start, team, topic]);

  // A topic from the landing page starts a new draft; else the one that was left is back.
  const source = topic ? key : search;
  const keep = useCallback((draft: ResearchDraft) => draftStore.save(source, draft), [source]);
  const form = (initial: () => ResearchDraft) => (
    <div className={cn(sheetClasses, "p-5 sm:p-8")}>
      <ResearchForm
        // A plan or a project that arrives later must not replace what is being written.
        key={search}
        meta={meta}
        usage={usage.usage}
        starter={starter}
        projects={projects.data}
        savedTeam={savedTeam}
        initial={draftStore.load(source) ?? initial()}
        onDraft={keep}
      />
    </div>
  );

  return (
    <Page>
      <PageHeader title={title}>
        {intro}
      </PageHeader>
      {runId ? (
        <Resourceful resource={run} name="the earlier run">
          {(job) => form(() => (continuedId ? continuing : fromRun)(job, job.own?.project_id ?? null))}
        </Resourceful>
      ) : projectId ? (
        <Resourceful resource={projects} name="the project">
          {(all) =>
            form(() => {
              const project = all.find((item) => item.id === projectId);
              return project ? inProject(EMPTY_DRAFT, project) : EMPTY_DRAFT;
            })
          }
        </Resourceful>
      ) : (
        form(() => ({ ...EMPTY_DRAFT, topic }))
      )}
    </Page>
  );
}
