import { ListChecks } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, isAbortError, toApiError, type ApiError } from "../../lib/api";
import type { ResearchDraft } from "../../lib/draft";
import type { Plan, PlanRequest, Team } from "../../lib/types";
import { PlanEditor } from "../plan/PlanEditor";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { Spinner } from "../ui/Spinner";
import { ErrorNotice } from "./ErrorNotice";

interface PlanSectionProps {
  draft: ResearchDraft;
  team: Team;
  onChange: (change: Pick<ResearchDraft, "plan" | "plannedFor">) => void;
  /** The request to plan for, or null if the form has an error that has to be shown first. */
  request: () => PlanRequest | null;
  most: number;
  /** Whether the server can search for papers. */
  papers: boolean;
  previewsPerHour: number | undefined;
  showErrors: boolean;
  disabled: boolean;
}

/** Look at the plan before the run starts, and change it. */
export function PlanSection({
  draft, team, onChange, request, most, papers, previewsPerHour, showErrors, disabled,
}: PlanSectionProps) {
  const [planning, setPlanning] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);

  const preview = async () => {
    const asked = request();
    if (!asked) return;
    controller.current?.abort();
    const { signal } = (controller.current = new AbortController());
    setPlanning(true);
    setError(null);
    try {
      const plan: Plan = await api.plan(asked, signal);
      onChange({ plan, plannedFor: asked.topic });
    } catch (caught) {
      if (!isAbortError(caught)) setError(toApiError(caught));
    } finally {
      if (!signal.aborted) setPlanning(false);
    }
  };

  const { plan } = draft;
  const further = draft.continues !== null;
  let about =
    "The Planner splits the topic into questions when the run starts. You can look at them first and change them.";
  if (draft.continues) about = `Only these are researched. The findings of “${draft.continues.topic}” are kept.`;
  else if (plan) about = "The run works on these questions. Change them as you like.";
  const changed = !further && plan !== null && draft.plannedFor !== draft.topic.trim();
  return (
    <section aria-labelledby="plan-heading">
      <h2 id="plan-heading" className="text-sm font-semibold">
        {further ? "Further questions" : "Plan"}
      </h2>
      <p className="mt-0.5 max-w-[65ch] text-sm leading-5 text-fg-muted">
        {about}
      </p>
      {changed && (
        <Alert tone="warning" className="mt-3">
          The topic has changed since this plan was made.
        </Alert>
      )}
      {plan && (
        <div className="mt-4">
          <PlanEditor
            plan={plan}
            onChange={(next) => onChange({ plan: next, plannedFor: draft.plannedFor })}
            most={most}
            papers={papers}
            researchers={team.researchers}
            showErrors={showErrors}
          />
        </div>
      )}
      {error && <ErrorNotice error={error} className="mt-3" />}
      {!further && (
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
          <Button variant="secondary" size="sm" onClick={() => void preview()} disabled={planning || disabled}>
            {planning ? <Spinner /> : <ListChecks aria-hidden="true" className="size-4" />}
            {planning ? "Planning…" : plan ? "Plan again" : "Preview the plan"}
          </Button>
          {plan && (
            <Button variant="ghost" size="sm" onClick={() => onChange({ plan: null, plannedFor: "" })}>
              Leave it to the Planner
            </Button>
          )}
          {!plan && previewsPerHour !== undefined && (
            <span className="text-sm text-fg-subtle">{previewsPerHour} previews an hour, apart from your runs.</span>
          )}
        </div>
      )}
    </section>
  );
}
