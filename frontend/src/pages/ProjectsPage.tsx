import { Plus } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { ProjectDialog } from "../components/projects/ProjectDialog";
import { ProjectList } from "../components/projects/ProjectList";
import { useWorkspace } from "../components/shell/workspaceContext";
import { Button } from "../components/ui/Button";
import { Empty } from "../components/ui/Empty";
import { useNotice } from "../components/ui/noticeContext";
import { Page } from "../components/ui/Page";
import { PageHeader } from "../components/ui/PageHeader";
import { Resourceful } from "../components/ui/Resourceful";
import { Section } from "../components/ui/Section";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useNow } from "../hooks/useNow";
import { api } from "../lib/api";
import type { ProjectIn } from "../lib/types";

export default function ProjectsPage() {
  useDocumentTitle("Projects");
  const navigate = useNavigate();
  const notify = useNotice();
  const now = useNow(60_000);
  const { projects } = useWorkspace();
  const [creating, setCreating] = useState(false);

  const create = async (project: ProjectIn) => {
    const created = await api.createProject(project);
    projects.update((all) => [created, ...all]);
    notify(`“${created.name}” is created.`);
    void navigate(`/projects/${created.id}`);
  };
  const newProject = (
    <Button onClick={() => setCreating(true)}>
      <Plus aria-hidden="true" className="size-4" />
      New project
    </Button>
  );

  return (
    <Page>
      <PageHeader title="Projects" actions={newProject}>
        A project keeps runs on one subject together, with instructions that every new run starts with.
      </PageHeader>
      <Resourceful resource={projects} name="projects">
        {(all) => {
          const open = all.filter((project) => !project.archived);
          const archived = all.filter((project) => project.archived);
          return (
            <>
              {open.length > 0 ? (
                <ProjectList projects={open} now={now} />
              ) : (
                <Empty title={archived.length > 0 ? "Every project is archived" : "No projects yet"}>
                  Use one when a question takes more than a single run. Runs you already have can be moved into it.
                </Empty>
              )}
              {archived.length > 0 && (
                <Section title="Archived">
                  <ProjectList projects={archived} now={now} />
                </Section>
              )}
            </>
          );
        }}
      </Resourceful>
      <ProjectDialog
        open={creating}
        title="New project"
        action="Create project"
        onSave={create}
        onClose={() => setCreating(false)}
      />
    </Page>
  );
}
