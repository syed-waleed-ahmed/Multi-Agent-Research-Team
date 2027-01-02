import { RefreshCw } from "lucide-react";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import type { Resource } from "../../hooks/useResource";
import type { StartResearch } from "../../hooks/useStartResearch";
import { ApiError } from "../../lib/api";
import {
  STANDARD_TEAM,
  cleanPlan,
  hasTeamErrors,
  inProject,
  planErrors,
  teamDifferences,
  teamErrors,
  toTeam,
  toTeamDraft,
  type ResearchDraft,
} from "../../lib/draft";
import { DEPTH_INFO, REPORT_STYLE_INFO, depthDescription } from "../../lib/labels";
import { LIMIT_REACHED, runsLeft } from "../../lib/quota";
import {
  MIN_TOPIC_CHARS,
  type Depth,
  type MetaOut,
  type PlanRequest,
  type ProjectOut,
  type ReportStyle,
  type Team,
  type UsageOut,
} from "../../lib/types";
import { TeamFields } from "../team/TeamFields";
import { Button } from "../ui/Button";
import { Choice } from "../ui/Choice";
import { Disclosure } from "../ui/Disclosure";
import { TextField } from "../ui/Field";
import { Select } from "../ui/Select";
import { Skeleton } from "../ui/Skeleton";
import { Spinner } from "../ui/Spinner";
import { ErrorNotice } from "./ErrorNotice";
import { PlanSection } from "./PlanSection";

const DEPTHS: Depth[] = ["quick", "standard", "deep"];
const STYLES: ReportStyle[] = ["technical_report", "executive_brief", "tutorial"];
/** As many questions as the API takes, until the server has told its limits. */
const MOST_QUESTIONS = 6;
const NOT_CONFIGURED = new ApiError(
  503,
  "not_configured",
  "This server has no language model configured, so research runs cannot start.",
);

interface ResearchFormProps {
  meta: MetaOut | null;
  usage: UsageOut | null;
  starter: StartResearch;
  /** Null until they are loaded. */
  projects: readonly ProjectOut[] | null;
  /** The team that the visitor has saved; a run starts with it unless it is changed here. */
  savedTeam: Resource<Team>;
  initial: ResearchDraft;
  /** Called with every change, e.g. to keep the draft. */
  onDraft: (draft: ResearchDraft) => void;
}

/** What to find out and how. Mount it again to start from another draft. */
export function ResearchForm({
  meta, usage, starter, projects, savedTeam, initial, onDraft,
}: ResearchFormProps) {
  const ids = useId();
  const [draft, setDraft] = useState(initial);
  /** How often the visitor tried to go on; errors are shown after the first time. */
  const [attempts, setAttempts] = useState(0);
  const formRef = useRef<HTMLFormElement>(null);

  const change = (part: Partial<ResearchDraft>) => {
    const next = { ...draft, ...part };
    setDraft(next);
    onDraft(next);
  };

  const limits = meta?.limits;
  const models = meta?.models ?? [];
  // A model of an older run or of a project may be gone.
  const model = (models.find((item) => item.id === draft.model) ?? models.find((item) => item.default) ?? models[0])?.id;
  const notConfigured = meta !== null && models.length === 0;
  const depthLimit = meta?.depth_limits.find((item) => item.id === draft.depth);
  const most = depthLimit?.questions ?? MOST_QUESTIONS;

  const teamDraft = draft.team ?? toTeamDraft(savedTeam.data ?? STANDARD_TEAM);
  const team = toTeam(teamDraft);
  const differences = teamDifferences(team);
  const wrongTeam = teamErrors(teamDraft);
  // Without the saved team a run would quietly start with another one.
  const teamKnown = draft.team !== null || savedTeam.data !== null;

  const topic = draft.topic.trim();
  const topicError =
    topic.length < MIN_TOPIC_CHARS
      ? `Enter at least ${MIN_TOPIC_CHARS} characters.`
      : limits && topic.length > limits.max_topic_chars
        ? `Keep the topic under ${limits.max_topic_chars} characters.`
        : null;
  const instructionsError =
    limits && draft.instructions.trim().length > limits.max_instructions_chars
      ? `Keep instructions under ${limits.max_instructions_chars} characters.`
      : null;
  const wrongPlan =
    draft.plan !== null && (draft.plan.questions.length > most || planErrors(draft.plan).some(Boolean));
  const left = usage ? runsLeft(usage) : null;
  // The project of an older draft or run may be deleted.
  const projectId = projects && !projects.some((project) => project.id === draft.projectId) ? null : draft.projectId;

  // Move to the first field with an error once it is on the page.
  useEffect(() => {
    if (attempts === 0) return;
    const field = formRef.current?.querySelector<HTMLElement>('[aria-invalid="true"]');
    const closed = field?.closest("details");
    if (closed) closed.open = true;
    field?.focus();
  }, [attempts]);

  /** What the Planner gets to see; null after showing what is wrong. */
  const planRequest = (): PlanRequest | null => {
    if (topicError || instructionsError || hasTeamErrors(wrongTeam)) {
      setAttempts((value) => value + 1);
      return null;
    }
    return {
      topic,
      instructions: draft.instructions.trim() || null,
      depth: draft.depth,
      team: differences.length > 0 ? team : null,
    };
  };

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (wrongPlan) setAttempts((value) => value + 1);
    const request = planRequest();
    if (!request || wrongPlan || starter.submitting || notConfigured || !teamKnown) return;
    void starter.start({
      ...request,
      report_style: draft.style,
      model,
      project_id: projectId,
      plan: draft.plan && cleanPlan(draft.plan, team.researchers),
      ...(draft.continues ? { continues: draft.continues.id } : {}),
    });
  };

  const open = (projects ?? []).filter((project) => !project.archived || project.id === projectId);
  const chooseProject = (id: string) => {
    const project = open.find((item) => item.id === id);
    if (!project) return change({ projectId: null });
    const next = inProject(draft, project);
    change(draft.instructions.trim() ? { ...next, instructions: draft.instructions } : next);
  };

  const plan = (
    <PlanSection
      draft={draft}
      team={team}
      onChange={change}
      request={planRequest}
      most={most}
      papers={(depthLimit?.papers ?? 0) > 0}
      previewsPerHour={limits?.plans_per_ip_per_hour}
      showErrors={attempts > 0}
      disabled={notConfigured || !teamKnown || starter.submitting}
    />
  );

  return (
    <form ref={formRef} onSubmit={onSubmit} noValidate aria-label="New research" className="space-y-7">
      {notConfigured && <ErrorNotice error={NOT_CONFIGURED} />}

      {open.length > 0 && (
        <div>
          <label htmlFor={`${ids}-project`} className="text-sm font-semibold">
            Project
          </label>
          <Select
            id={`${ids}-project`}
            value={projectId ?? ""}
            onChange={(event) => chooseProject(event.target.value)}
            className="mt-1.5 w-full sm:max-w-md"
          >
            <option value="">No project</option>
            {open.map((project) => (
              <option key={project.id} value={project.id}>
                {project.name}
              </option>
            ))}
          </Select>
        </div>
      )}

      {draft.continues && plan}

      <TextField
        label="Research topic"
        name="topic"
        rows={3}
        required
        value={draft.topic}
        onChange={(value) => change({ topic: value })}
        max={limits?.max_topic_chars}
        placeholder="e.g. How do vector databases support retrieval-augmented generation?"
        error={attempts > 0 ? topicError : null}
      />
      <TextField
        label="Instructions"
        name="instructions"
        optional
        rows={2}
        value={draft.instructions}
        onChange={(value) => change({ instructions: value })}
        max={limits?.max_instructions_chars}
        placeholder="e.g. Prefer open-source options. Write for backend engineers."
        error={instructionsError}
      />

      <Choice<Depth>
        legend="Depth"
        value={draft.depth}
        onChange={(depth) => change({ depth })}
        options={DEPTHS.map((value) => ({
          value,
          title: DEPTH_INFO[value].label,
          description: depthDescription(value, meta?.depth_limits),
        }))}
      />
      <Choice<ReportStyle>
        legend="Report style"
        value={draft.style}
        onChange={(style) => change({ style })}
        options={STYLES.map((value) => ({
          value,
          title: REPORT_STYLE_INFO[value].label,
          description: REPORT_STYLE_INFO[value].description,
        }))}
      />

      <div>
        <label htmlFor={`${ids}-model`} className="text-sm font-semibold">
          Model
        </label>
        {meta ? (
          <Select
            id={`${ids}-model`}
            name="model"
            value={model ?? ""}
            onChange={(event) => change({ model: event.target.value })}
            disabled={models.length === 0}
            className="mt-1.5 w-full sm:max-w-md"
          >
            {models.map((item) => (
              <option key={item.id} value={item.id}>
                {item.id} ({item.provider}{item.default ? ", default" : ""})
              </option>
            ))}
          </Select>
        ) : (
          <Skeleton className="mt-1.5 h-10 w-full sm:max-w-md" />
        )}
      </div>

      {!teamKnown && savedTeam.error ? (
        <ErrorNotice
          error={savedTeam.error}
          actions={
            <Button variant="secondary" size="sm" onClick={savedTeam.refresh}>
              <RefreshCw aria-hidden="true" className="size-4" />
              Try again
            </Button>
          }
        />
      ) : (
        <Disclosure
          title="Team for this run"
          summary={!teamKnown ? "loading…" : differences.length > 0 ? differences.join(", ") : "the standard team"}
        >
          {teamKnown && (
            <TeamFields
              agents={meta?.agents ?? []}
              draft={teamDraft}
              errors={wrongTeam}
              onChange={(part) => change({ team: { ...teamDraft, ...part } })}
            />
          )}
        </Disclosure>
      )}

      {!draft.continues && plan}

      {starter.error && <ErrorNotice error={starter.error} />}

      <div className="flex flex-col gap-3 border-t border-line pt-6 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-sm leading-5 text-fg-muted">
          {left === null
            ? "Each run counts toward a small quota for every visitor."
            : left.count === 0
              ? LIMIT_REACHED[left.limit]
              : `You can start ${left.count} more ${left.count === 1 ? "run" : "runs"} now.`}
        </p>
        <Button
          type="submit"
          size="lg"
          disabled={starter.submitting || notConfigured || !teamKnown}
          className="w-full sm:w-auto"
        >
          {starter.submitting && <Spinner />}
          {starter.submitting ? "Starting…" : "Start research"}
        </Button>
      </div>
    </form>
  );
}
