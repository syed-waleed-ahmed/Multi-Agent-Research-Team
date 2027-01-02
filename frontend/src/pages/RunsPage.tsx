import { Columns2, FolderInput, Pin, PinOff, Play, Plus, Trash } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { EarlierRuns } from "../components/research/EarlierRuns";
import { ErrorNotice } from "../components/research/ErrorNotice";
import { DeleteRuns } from "../components/runs/DeleteRuns";
import { MoveRuns } from "../components/runs/MoveRuns";
import { RunItem } from "../components/runs/RunItem";
import { useRunActions } from "../components/runs/useRunActions";
import { useWorkspace } from "../components/shell/workspaceContext";
import { Button } from "../components/ui/Button";
import { Empty } from "../components/ui/Empty";
import { FilterButtons, type FilterOption } from "../components/ui/FilterButtons";
import { Page } from "../components/ui/Page";
import { PageHeader } from "../components/ui/PageHeader";
import { Resourceful } from "../components/ui/Resourceful";
import { SearchField } from "../components/ui/SearchField";
import { Select } from "../components/ui/Select";
import { buttonClasses, sheetClasses } from "../components/ui/styles";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useNow } from "../hooks/useNow";
import { useRuns } from "../hooks/useRuns";
import { cn } from "../lib/cn";
import { needsAttention } from "../lib/runs";
import type { RunOut, RunQuery } from "../lib/types";

type Show = "all" | "active" | "completed" | "failed" | "cancelled" | "pinned";

const SHOW: Record<Show, { label: string; query: Partial<RunQuery> }> = {
  all: { label: "All", query: {} },
  active: { label: "In progress", query: { status: ["queued", "running"] } },
  completed: { label: "Completed", query: { status: ["succeeded"] } },
  failed: { label: "Failed", query: { status: ["failed"] } },
  cancelled: { label: "Cancelled", query: { status: ["cancelled"] } },
  pinned: { label: "Pinned", query: { pinned: true } },
};
const SHOW_OPTIONS: FilterOption<Show>[] = (Object.keys(SHOW) as Show[]).map((value) => ({
  value,
  label: SHOW[value].label,
}));

const isShow = (value: string | null): value is Show => value !== null && Object.hasOwn(SHOW, value);

/** Every run of the workspace, to be found, compared, moved and deleted. */
export default function RunsPage() {
  useDocumentTitle("Research");
  const navigate = useNavigate();
  const now = useNow(30_000);
  const { projects } = useWorkspace();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const project = params.get("project") ?? "";
  const shown = params.get("show");
  const show = isShow(shown) ? shown : "all";
  const filtered = q !== "" || project !== "" || show !== "all";

  const runs = useRuns({ q, project, ...SHOW[show].query });
  const changed = () => {
    runs.refresh();
    projects.refresh();
  };
  const actions = useRunActions(changed);
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const [deleting, setDeleting] = useState<readonly RunOut[] | null>(null);
  const [moving, setMoving] = useState<readonly RunOut[] | null>(null);

  const filter = (name: string, value: string) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (value) next.set(name, value);
        else next.delete(name);
        return next;
      },
      { replace: true },
    );
  const pick = (id: string) =>
    setPicked((current) => {
      const next = new Set(current);
      if (!next.delete(id)) next.add(id);
      return next;
    });

  // A run that a filter hides is not part of what the buttons act on.
  const chosen = runs.data?.runs.filter((run) => picked.has(run.id)) ?? [];
  const comparable = chosen.length === 2 && chosen.every((run) => run.result_available);
  const projectOfAll = chosen.every((run) => run.project_id === chosen[0]?.project_id) ? chosen[0]?.project_id : null;

  return (
    <Page>
      <PageHeader
        title="Research"
        actions={
          <Link to="/research/new" className={buttonClasses("primary")}>
            <Plus aria-hidden="true" className="size-4" />
            New research
          </Link>
        }
      />

      <div className="space-y-4">
        <div className="flex flex-wrap gap-3">
          <SearchField
            label="Search topics"
            value={q}
            onChange={(value) => filter("q", value)}
            className="w-full sm:w-72"
          />
          {(projects.data?.length ?? 0) > 0 && (
            <Select
              aria-label="Project"
              value={project}
              onChange={(event) => filter("project", event.target.value)}
              className="w-full sm:w-60"
            >
              <option value="">Every project</option>
              <option value="none">Without a project</option>
              {projects.data?.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </Select>
          )}
        </div>
        <FilterButtons
          label="Show"
          options={SHOW_OPTIONS}
          value={show}
          onChange={(value) => filter("show", value === "all" ? "" : value)}
        />

        {actions.error && <ErrorNotice error={actions.error} />}

        <Resourceful resource={runs} name="your research">
          {({ runs: list, total }) =>
            list.length === 0 ? (
              filtered ? (
                <Empty
                  title="No run matches"
                  actions={
                    <Button variant="secondary" size="sm" onClick={() => setParams({}, { replace: true })}>
                      Show all runs
                    </Button>
                  }
                />
              ) : (
                <Empty
                  title="Nothing researched yet"
                  actions={
                    <Link to="/research/new" className={buttonClasses("secondary", "sm")}>
                      Start with a topic
                    </Link>
                  }
                >
                  Every run is listed here with what came of it. Only this browser, and where you open your recovery
                  file, can see the list.
                </Empty>
              )
            ) : (
              <div className={sheetClasses}>
                <div
                  className={cn(
                    "flex min-h-13 flex-wrap items-center gap-2 border-b border-line px-4 py-2 sm:px-5",
                    chosen.length > 0 && "sticky top-14 z-10 bg-accent-soft lg:top-0",
                  )}
                >
                  <p role="status" className="mr-auto text-sm font-medium tabular-nums">
                    {chosen.length > 0
                      ? `${chosen.length} selected`
                      : `${total} ${total === 1 ? "run" : "runs"}`}
                  </p>
                  {chosen.length > 0 && (
                    <>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={!comparable}
                        title={comparable ? undefined : "Select two completed runs to compare them"}
                        onClick={() => void navigate(`/compare?a=${chosen[1]?.id}&b=${chosen[0]?.id}`)}
                      >
                        <Columns2 aria-hidden="true" className="size-4" />
                        Compare
                      </Button>
                      {(projects.data?.length ?? 0) > 0 && (
                        <Button variant="secondary" size="sm" onClick={() => setMoving(chosen)}>
                          <FolderInput aria-hidden="true" className="size-4" />
                          Move
                        </Button>
                      )}
                      <Button variant="danger" size="sm" onClick={() => setDeleting(chosen)}>
                        <Trash aria-hidden="true" className="size-4" />
                        Delete
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => setPicked(new Set())}>
                        Clear
                      </Button>
                    </>
                  )}
                </div>
                <ul aria-label="Runs" className="divide-y divide-line">
                  {list.map((run) => (
                    <RunItem
                      key={run.id}
                      run={run}
                      now={now}
                      projects={projects.data ?? []}
                      lead={
                        <input
                          type="checkbox"
                          aria-label={`Select “${run.topic}”`}
                          checked={picked.has(run.id)}
                          onChange={() => pick(run.id)}
                          className="mt-1 size-4 accent-accent-line"
                        />
                      }
                      actions={
                        <>
                          {needsAttention(run) && (
                            <Button
                              variant="secondary"
                              size="sm"
                              disabled={actions.busy === run.id}
                              onClick={() => void actions.resume(run.id)}
                            >
                              <Play aria-hidden="true" className="size-4" />
                              Continue
                            </Button>
                          )}
                          <button
                            type="button"
                            aria-pressed={run.pinned}
                            aria-label={`Pin “${run.topic}”`}
                            title={run.pinned ? "Unpin: delete it after a while" : "Pin: keep it for good"}
                            disabled={actions.busy === run.id}
                            onClick={() => void actions.pin(run)}
                            className={buttonClasses("ghost", "icon", run.pinned ? "text-accent" : undefined)}
                          >
                            {run.pinned ? (
                              <PinOff aria-hidden="true" className="size-4" />
                            ) : (
                              <Pin aria-hidden="true" className="size-4" />
                            )}
                          </button>
                        </>
                      }
                    />
                  ))}
                </ul>
                {runs.more && (
                  <div className="border-t border-line p-3 text-center">
                    <Button variant="ghost" size="sm" onClick={runs.more} disabled={runs.loading}>
                      {runs.loading ? "Loading…" : `Show more (${list.length} of ${total})`}
                    </Button>
                  </div>
                )}
              </div>
            )
          }
        </Resourceful>
      </div>

      <EarlierRuns />

      <DeleteRuns
        runs={deleting}
        onClose={() => setDeleting(null)}
        onDeleted={() => {
          setPicked(new Set());
          changed();
        }}
      />
      <MoveRuns
        runs={moving?.map((run) => run.id) ?? null}
        current={projectOfAll ?? null}
        projects={projects.data ?? []}
        onClose={() => setMoving(null)}
        onMoved={changed}
      />
    </Page>
  );
}
