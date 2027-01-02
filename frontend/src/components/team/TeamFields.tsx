import { Plus, X } from "lucide-react";
import { useId, useRef, type ReactNode } from "react";
import { FOCUS_MAX, MAX_OWN_RESEARCHERS, NAME_MAX, NOTE_MAX, type TeamDraft, type TeamErrors } from "../../lib/draft";
import type { AgentOut, CodeChoice } from "../../lib/types";
import { TextField } from "../ui/Field";
import { Select } from "../ui/Select";
import { buttonClasses, checkboxClasses, checkboxLabelClasses } from "../ui/styles";

const CODE_CHOICES: Record<CodeChoice, string> = {
  auto: "When the Planner thinks it helps",
  always: "In every report",
  never: "Never",
};

interface PartProps {
  draft: TeamDraft;
  errors: TeamErrors;
  onChange: (change: Partial<TeamDraft>) => void;
}

/** The visitor's own Researchers; each one gets one of the questions of a run. */
function OwnResearchers({ draft, errors, onChange }: PartProps) {
  const addRef = useRef<HTMLButtonElement>(null);
  const own = draft.researchers;
  const change = (index: number, part: Partial<(typeof own)[number]>) =>
    onChange({ researchers: own.map((one, other) => (other === index ? { ...one, ...part } : one)) });
  const remove = (index: number) => {
    onChange({ researchers: own.filter((_, other) => other !== index) });
    // The button that was pressed is gone if it belonged to the last one.
    if (index === own.length - 1) addRef.current?.focus();
  };

  return (
    <div>
      <p className="text-sm font-semibold">Your own Researchers</p>
      <p className="mt-0.5 max-w-[65ch] text-sm leading-5 text-fg-muted">
        Each one gets one of the questions and looks at the topic from its own side. A run asks no more questions than
        without them.
      </p>
      {own.length > 0 && (
        <ul className="mt-3 space-y-4">
          {own.map((one, index) => (
            <li key={index} className="border-l-2 border-line-strong pl-4">
              <div className="flex items-start gap-2">
                <TextField
                  label="Name"
                  value={one.name}
                  onChange={(name) => change(index, { name })}
                  max={NAME_MAX}
                  error={errors.researchers[index]?.name}
                  placeholder="e.g. Skeptic"
                  className="max-w-sm flex-1"
                />
                <button
                  type="button"
                  aria-label={`Remove Researcher ${one.name || index + 1}`}
                  onClick={() => remove(index)}
                  className={buttonClasses("ghost", "icon", "mt-7.5")}
                >
                  <X aria-hidden="true" className="size-4" />
                </button>
              </div>
              <TextField
                label="Looks for"
                value={one.focus}
                onChange={(focus) => change(index, { focus })}
                max={FOCUS_MAX}
                error={errors.researchers[index]?.focus}
                placeholder="e.g. risks, costs, and what critics say"
                className="mt-3"
              />
            </li>
          ))}
        </ul>
      )}
      <button
        ref={addRef}
        type="button"
        disabled={own.length >= MAX_OWN_RESEARCHERS}
        onClick={() => onChange({ researchers: [...own, { name: "", focus: "" }] })}
        className={buttonClasses("secondary", "sm", "mt-3")}
      >
        <Plus aria-hidden="true" className="size-4" />
        {own.length >= MAX_OWN_RESEARCHERS ? `${MAX_OWN_RESEARCHERS} are the most` : "Add a Researcher"}
      </button>
    </div>
  );
}

function Sites({ draft, errors, onChange }: PartProps) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <TextField
        label="Use only these sites"
        optional
        rows={2}
        value={draft.only_sites}
        onChange={(only_sites) => onChange({ only_sites })}
        hint="One on each line."
        error={errors.only_sites}
        placeholder="e.g. who.int"
      />
      <TextField
        label="Leave these sites out"
        optional
        rows={2}
        value={draft.blocked_sites}
        onChange={(blocked_sites) => onChange({ blocked_sites })}
        hint="One on each line."
        error={errors.blocked_sites}
        placeholder="e.g. example.com"
      />
    </div>
  );
}

/** Whether the questions of a run start with what earlier runs of the workspace found. */
function Memory({ draft, onChange }: Omit<PartProps, "errors">) {
  const hint = useId();
  return (
    <div>
      <label className={checkboxLabelClasses}>
        <input
          type="checkbox"
          checked={draft.memory ?? false}
          onChange={(event) => onChange({ memory: event.target.checked })}
          aria-describedby={hint}
          className={checkboxClasses}
        />
        Use findings of earlier runs
      </label>
      <p id={hint} className="mt-0.5 max-w-[65ch] text-sm leading-5 text-fg-muted">
        Each question gets up to three confirmed findings from recent runs in this workspace. The web is searched as
        always, and the evidence shows which findings are older.
      </p>
    </div>
  );
}

interface TeamFieldsProps extends PartProps {
  /** The team of the server, in the order of a run. */
  agents: readonly AgentOut[];
}

/** What a visitor can change about each agent of the team. */
export function TeamFields({ agents, ...part }: TeamFieldsProps) {
  const ids = useId();
  const { draft, errors, onChange } = part;
  const note = (name: "planner_note" | "researcher_note" | "writer_note", placeholder: string) => (
    <TextField
      label="Note"
      optional
      rows={2}
      value={draft[name]}
      onChange={(value) => onChange({ [name]: value })}
      max={NOTE_MAX}
      error={errors[name]}
      placeholder={placeholder}
    />
  );
  const settings: Record<string, ReactNode> = {
    planning: note("planner_note", "e.g. Always ask about costs as well."),
    research: (
      <div className="space-y-6">
        {note("researcher_note", "e.g. Prefer figures with a year.")}
        <OwnResearchers {...part} />
        <Sites {...part} />
        <Memory draft={draft} onChange={onChange} />
      </div>
    ),
    coding: (
      <div>
        <label htmlFor={`${ids}-code`} className="text-sm font-semibold">
          Write a code example
        </label>
        <Select
          id={`${ids}-code`}
          value={draft.code}
          onChange={(event) => onChange({ code: event.target.value as CodeChoice })}
          className="mt-1.5 w-full max-w-sm"
        >
          {Object.entries(CODE_CHOICES).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
      </div>
    ),
    writing: note("writer_note", "e.g. Write for readers without a technical background."),
    checking: (
      <p className="max-w-[65ch] text-sm leading-6 text-fg-muted">
        It takes no settings, so that “confirmed” means the same in every report.
      </p>
    ),
  };

  return (
    <ol className="divide-y divide-line">
      {agents.map((agent) => (
        <li key={agent.stage} className="grid gap-x-8 gap-y-3 py-6 first:pt-0 last:pb-0 md:grid-cols-[13rem_minmax(0,1fr)]">
          <div>
            <h3 className="text-base font-bold">{agent.name}</h3>
            <p className="mt-1 text-sm leading-5 text-fg-muted">{agent.task}</p>
          </div>
          <div className="min-w-0">{settings[agent.stage]}</div>
        </li>
      ))}
    </ol>
  );
}
