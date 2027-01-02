import { Archive, ArchiveRestore, CopyPlus, Pencil, Plus, Trash } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { DeleteProject } from "../components/projects/DeleteProject";
import { ProjectDialog } from "../components/projects/ProjectDialog";
import { ErrorNotice } from "../components/research/ErrorNotice";
import { RunItem } from "../components/runs/RunItem";
import { useWorkspace } from "../components/shell/workspaceContext";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Empty } from "../components/ui/Empty";
import { useNotice } from "../components/ui/noticeContext";
import { Page } from "../components/ui/Page";
import { PageHeader } from "../components/ui/PageHeader";
import { Resourceful } from "../components/ui/Resourceful";
import { Section } from "../components/ui/Section";
import { buttonClasses, sheetClasses, textLinkClasses } from "../components/ui/styles";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useNow } from "../hooks/useNow";
import { useRuns } from "../hooks/useRuns";
import { api, toApiError, type ApiError } from "../lib/api";
import { depthLabel, reportStyleLabel } from "../lib/labels";
import type { ProjectIn, ProjectOut } from "../lib/types";

const settingsOf = ({ name, objective, instructions, depth, report_style, model }: ProjectOut): ProjectIn => ({
  name,
  objective,
  instructions,
  depth,
  report_style,
  model,
});

function Project({ project }: { project: ProjectOut }) {
  const navigate = useNavigate();
  const notify = useNotice();
  const now = useNow(30_000);
  const { projects } = useWorkspace();
  const runs = useRuns({ project: project.id });
  const [dialog, setDialog] = useState<"edit" | "delete" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  useDocumentTitle(project.name);

  const attempt = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      projects.refresh();
    } catch (caught) {
      setError(toApiError(caught));
    } finally {
      setBusy(false);
    }
  };
  const archive = () =>
    attempt(async () => {
      await api.changeProject(project.id, { archived: !project.archived });
      notify(project.archived ? "The project is open again." : "The project is archived. Its runs stay.");
    });
  const duplicate = () =>
    attempt(async () => {
      const copy = await api.createProject({ ...settingsOf(project), name: `${project.name} (copy)`.slice(0, 120) });
      projects.update((all) => [copy, ...all]);
      notify("The settings are copied. The runs stay in the first project.");
      void navigate(`/projects/${copy.id}`);
    });

  return (
    <>
      <div>
        <p className="mb-2 text-sm">
          <Link to="/projects" className={textLinkClasses}>
            Projects
          </Link>
        </p>
        <PageHeader
          title={project.name}
          actions={
            !project.archived && (
              <Link to={`/research/new?project=${project.id}`} className={buttonClasses("primary")}>
                <Plus aria-hidden="true" className="size-4" />
                New research here
              </Link>
            )
          }
        >
          {project.objective}
        </PageHeader>
      </div>

      <div className="space-y-4">
        {project.archived && <Badge size="md">Archived</Badge>}
        <dl className="flex flex-wrap gap-x-6 gap-y-1.5 text-sm">
          <div className="flex gap-1.5">
            <dt className="text-fg-subtle">Depth</dt>
            <dd className="font-semibold">{depthLabel(project.depth)}</dd>
          </div>
          <div className="flex gap-1.5">
            <dt className="text-fg-subtle">Style</dt>
            <dd className="font-semibold">{reportStyleLabel(project.report_style)}</dd>
          </div>
        </dl>
        {project.instructions && (
          <p className="max-w-[68ch] border-l-[3px] border-line-strong pl-3 text-sm leading-6 wrap-break-word text-fg-muted">
            <span className="font-medium text-fg">Instructions:</span> {project.instructions}
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" size="sm" onClick={() => setDialog("edit")}>
            <Pencil aria-hidden="true" className="size-4" />
            Edit
          </Button>
          <Button variant="secondary" size="sm" onClick={() => void duplicate()} disabled={busy}>
            <CopyPlus aria-hidden="true" className="size-4" />
            Duplicate
          </Button>
          <Button variant="secondary" size="sm" onClick={() => void archive()} disabled={busy}>
            {project.archived ? (
              <ArchiveRestore aria-hidden="true" className="size-4" />
            ) : (
              <Archive aria-hidden="true" className="size-4" />
            )}
            {project.archived ? "Open again" : "Archive"}
          </Button>
          <Button variant="danger" size="sm" onClick={() => setDialog("delete")}>
            <Trash aria-hidden="true" className="size-4" />
            Delete
          </Button>
        </div>
        {error && <ErrorNotice error={error} />}
      </div>

      <Section
        title="Runs"
        aside={
          project.runs > 0 && (
            <Link to={`/research?project=${project.id}`} className={textLinkClasses}>
              Search, compare or move them
            </Link>
          )
        }
      >
        <Resourceful resource={runs} name="the runs of this project">
          {({ runs: list, total }) =>
            list.length === 0 ? (
              <Empty title="No runs in this project yet">
                Start one here, or move runs into it from the list of your research.
              </Empty>
            ) : (
              <div className={sheetClasses}>
                <ul aria-label="Runs" className="divide-y divide-line">
                  {list.map((run) => (
                    // The project is known here, so the rows do not repeat it.
                    <RunItem key={run.id} run={run} now={now} projects={[]} />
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
      </Section>

      <ProjectDialog
        open={dialog === "edit"}
        title="Edit project"
        action="Save"
        project={settingsOf(project)}
        onSave={async (changed) => {
          await api.changeProject(project.id, changed);
          projects.refresh();
          notify("The project is saved.");
        }}
        onClose={() => setDialog(null)}
      />
      <DeleteProject
        project={project}
        open={dialog === "delete"}
        onClose={() => setDialog(null)}
        onDeleted={projects.refresh}
      />
    </>
  );
}

export default function ProjectPage() {
  const { id } = useParams();
  const { projects } = useWorkspace();
  const project = projects.data?.find((item) => item.id === id);
  return (
    <Page>
      <Resourceful resource={projects} name="the project">
        {() =>
          project ? (
            <Project key={project.id} project={project} />
          ) : projects.loading ? (
            <p role="status">Loading the project…</p>
          ) : (
            <Empty
              title="There is no such project"
              actions={
                <Link to="/projects" className={buttonClasses("secondary", "sm")}>
                  Your projects
                </Link>
              }
            >
              It was deleted, or it belongs to another workspace.
            </Empty>
          )
        }
      </Resourceful>
    </Page>
  );
}
