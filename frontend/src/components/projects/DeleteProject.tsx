import { useState } from "react";
import { useNavigate } from "react-router";
import { api } from "../../lib/api";
import type { ProjectOut } from "../../lib/types";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { useNotice } from "../ui/noticeContext";
import { checkboxClasses } from "../ui/styles";

interface DeleteProjectProps {
  project: ProjectOut;
  open: boolean;
  onClose: () => void;
  onDeleted: () => void;
}

/** Deletes a project; its runs stay unless the visitor says otherwise. */
export function DeleteProject({ project, open, onClose, onDeleted }: DeleteProjectProps) {
  const navigate = useNavigate();
  const notify = useNotice();
  const [withRuns, setWithRuns] = useState(false);

  const remove = async () => {
    await api.deleteProject(project.id, withRuns);
    notify(`“${project.name}” is deleted.`);
    onDeleted();
    void navigate("/projects", { replace: true });
  };

  return (
    <ConfirmDialog
      open={open}
      onClose={() => {
        setWithRuns(false);
        onClose();
      }}
      title={`Delete “${project.name}”?`}
      action={withRuns ? "Delete project and runs" : "Delete project"}
      onConfirm={remove}
    >
      <p>The name, the objective and the instructions are deleted. This cannot be undone.</p>
      {project.runs > 0 && (
        <label className="mt-3 flex cursor-pointer items-start gap-2.5 text-fg">
          <input
            type="checkbox"
            checked={withRuns}
            onChange={(event) => setWithRuns(event.target.checked)}
            className={`mt-1 ${checkboxClasses}`}
          />
          <span>
            Delete its {project.runs === 1 ? "run" : `${project.runs} runs`} with their reports as well. Otherwise they
            stay in your research, in no project.
          </span>
        </label>
      )}
    </ConfirmDialog>
  );
}
