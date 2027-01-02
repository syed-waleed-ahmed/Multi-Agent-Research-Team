import { useId, useState } from "react";
import { api, toApiError, type ApiError } from "../../lib/api";
import type { ProjectOut } from "../../lib/types";
import { ErrorNotice } from "../research/ErrorNotice";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { useNotice } from "../ui/noticeContext";
import { Select } from "../ui/Select";

interface MoveRunsProps {
  /** Ids of the runs to move; null while the dialog is closed. */
  runs: readonly string[] | null;
  /** The project they are in now, if it is the same one. */
  current: string | null;
  projects: readonly ProjectOut[];
  onClose: () => void;
  onMoved: () => void;
}

function MoveForm({ runs, current, projects, onClose, onMoved }: MoveRunsProps & { runs: readonly string[] }) {
  const id = useId();
  const notify = useNotice();
  const [target, setTarget] = useState(current ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const move = async () => {
    setBusy(true);
    setError(null);
    try {
      for (const run of runs) await api.changeRun(run, { project_id: target || null });
      const name = projects.find((project) => project.id === target)?.name;
      const what = runs.length === 1 ? "The run is" : `${runs.length} runs are`;
      notify(name ? `${what} in “${name}” now.` : `${what} in no project now.`);
      onClose();
    } catch (caught) {
      setError(toApiError(caught));
      setBusy(false);
    } finally {
      onMoved();
    }
  };

  return (
    <div className="space-y-4">
      <div>
        <label htmlFor={id} className="text-sm font-semibold">
          Project
        </label>
        <Select id={id} value={target} onChange={(event) => setTarget(event.target.value)} className="mt-1.5 flex w-full">
          <option value="">No project</option>
          {projects.map((project) => (
            <option key={project.id} value={project.id}>
              {project.name}
              {project.archived ? " (archived)" : ""}
            </option>
          ))}
        </Select>
      </div>
      {error && <ErrorNotice error={error} />}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" onClick={onClose} disabled={busy}>
          Close
        </Button>
        <Button onClick={() => void move()} disabled={busy}>
          Move
        </Button>
      </div>
    </div>
  );
}

/** Puts runs into a project, or takes them out of it. */
export function MoveRuns(props: MoveRunsProps) {
  const { runs, onClose } = props;
  return (
    <Dialog
      open={runs !== null}
      onClose={onClose}
      title={runs && runs.length > 1 ? `Move ${runs.length} runs` : "Move the run"}
    >
      {runs && <MoveForm {...props} runs={runs} />}
    </Dialog>
  );
}
