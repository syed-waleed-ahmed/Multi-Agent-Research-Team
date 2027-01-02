import { useId, useState, type FormEvent } from "react";
import { useMeta } from "../../hooks/metaContext";
import { toApiError, type ApiError } from "../../lib/api";
import { DEPTH_INFO, REPORT_STYLE_INFO } from "../../lib/labels";
import type { Depth, ProjectIn, ReportStyle } from "../../lib/types";
import { ErrorNotice } from "../research/ErrorNotice";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { TextField } from "../ui/Field";
import { Select } from "../ui/Select";
import { Spinner } from "../ui/Spinner";

const NAME_MAX = 120;
const OBJECTIVE_MAX = 1000;

const NEW_PROJECT: ProjectIn = {
  name: "",
  objective: null,
  instructions: null,
  depth: "standard",
  report_style: "technical_report",
  model: null,
};

interface ProjectFormProps {
  project: ProjectIn;
  /** In words, e.g. "Create project". */
  action: string;
  onSave: (project: ProjectIn) => Promise<void>;
  onClose: () => void;
}

function ProjectForm({ project, action, onSave, onClose }: ProjectFormProps) {
  const ids = useId();
  const { meta } = useMeta();
  const [draft, setDraft] = useState(project);
  const [attempted, setAttempted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const change = (part: Partial<ProjectIn>) => setDraft((current) => ({ ...current, ...part }));

  const instructionsMax = meta?.limits.max_instructions_chars;
  const tooLong = (text: string | null, max: number | undefined) =>
    max !== undefined && (text ?? "").length > max ? `Keep it under ${max} characters.` : null;
  const errors = {
    name: !draft.name.trim() ? "Give the project a name." : tooLong(draft.name, NAME_MAX),
    objective: tooLong(draft.objective, OBJECTIVE_MAX),
    instructions: tooLong(draft.instructions, instructionsMax),
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setAttempted(true);
    if (errors.name || errors.objective || errors.instructions || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onSave({
        ...draft,
        name: draft.name.trim(),
        objective: draft.objective?.trim() || null,
        instructions: draft.instructions?.trim() || null,
      });
      onClose();
    } catch (caught) {
      setError(toApiError(caught));
      setBusy(false);
    }
  };

  return (
    <form onSubmit={(event) => void submit(event)} noValidate className="space-y-5">
      <TextField
        label="Name"
        required
        value={draft.name}
        onChange={(name) => change({ name })}
        max={NAME_MAX}
        error={attempted ? errors.name : null}
      />
      <TextField
        label="Objective"
        optional
        rows={2}
        value={draft.objective ?? ""}
        onChange={(objective) => change({ objective })}
        max={OBJECTIVE_MAX}
        hint="What the project is to find out. For you, the agents do not see it."
        error={errors.objective}
      />
      <TextField
        label="Instructions"
        optional
        rows={2}
        value={draft.instructions ?? ""}
        onChange={(instructions) => change({ instructions })}
        max={instructionsMax}
        hint="Filled in for every new run of the project."
        error={errors.instructions}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor={`${ids}-depth`} className="text-sm font-semibold">
            Depth
          </label>
          <Select
            id={`${ids}-depth`}
            value={draft.depth}
            onChange={(event) => change({ depth: event.target.value as Depth })}
            className="mt-1.5 flex w-full"
          >
            {Object.entries(DEPTH_INFO).map(([value, { label }]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </div>
        <div>
          <label htmlFor={`${ids}-style`} className="text-sm font-semibold">
            Report style
          </label>
          <Select
            id={`${ids}-style`}
            value={draft.report_style}
            onChange={(event) => change({ report_style: event.target.value as ReportStyle })}
            className="mt-1.5 flex w-full"
          >
            {Object.entries(REPORT_STYLE_INFO).map(([value, { label }]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </div>
      </div>
      {error && <ErrorNotice error={error} />}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy}>
          {busy && <Spinner />}
          {action}
        </Button>
      </div>
    </form>
  );
}

interface ProjectDialogProps extends Omit<ProjectFormProps, "project"> {
  open: boolean;
  title: string;
  /** The project to change; left out for a new one. */
  project?: ProjectIn;
}

/** Creates a project or changes one. */
export function ProjectDialog({ open, title, project = NEW_PROJECT, ...form }: ProjectDialogProps) {
  return (
    <Dialog open={open} onClose={form.onClose} title={title}>
      <ProjectForm project={project} {...form} />
    </Dialog>
  );
}
