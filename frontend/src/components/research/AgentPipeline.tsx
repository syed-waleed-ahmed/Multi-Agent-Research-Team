import { cn } from "../../lib/cn";
import { JOB_STATUS_LABEL, STAGE_STATUS_LABEL } from "../../lib/labels";
import { STAGE_ORDER, isTerminal, type JobOut, type StageOut } from "../../lib/types";
import { sheetClasses } from "../ui/styles";
import { AgentCard } from "./AgentCard";

function orderedStages(stages: StageOut[]): StageOut[] {
  const rank = (stage: StageOut) => {
    const index = STAGE_ORDER.indexOf(stage.stage as (typeof STAGE_ORDER)[number]);
    return index === -1 ? STAGE_ORDER.length : index;
  };
  return [...stages].sort((a, b) => rank(a) - rank(b));
}

/** Sentence announced to screen readers whenever the pipeline state changes. */
function announcement(job: JobOut, stages: StageOut[]): string {
  if (job.status === "queued") {
    return job.queue_position ? `Waiting in the queue, position ${job.queue_position}.` : "Waiting in the queue.";
  }
  if (job.status === "running") {
    const parts = stages
      .filter((stage) => stage.status !== "pending")
      .map((stage) => `${stage.agent} ${STAGE_STATUS_LABEL[stage.status].toLowerCase()}`);
    return parts.length ? `${parts.join(". ")}.` : "Starting the first agent.";
  }
  if (job.status === "succeeded") return "All three agents completed. The report is ready.";
  return `Research ${JOB_STATUS_LABEL[job.status].toLowerCase()}.`;
}

/** The routing slip: the agents in hand-off order, each signed off as it finishes. */
export function AgentPipeline({ job }: { job: JobOut }) {
  const stages = orderedStages(job.stages);
  const finished = stages.filter((stage) => stage.status === "completed").length;

  return (
    <section aria-labelledby="pipeline-heading" className={cn(sheetClasses, "print:hidden")}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-line px-4 py-3 sm:px-5">
        <h2 id="pipeline-heading" className="text-sm font-semibold">
          Agents
        </h2>
        <p className="text-sm text-fg-muted tabular-nums">
          {finished} of {stages.length} finished
        </p>
      </div>
      <p role="status" className="sr-only">
        {announcement(job, stages)}
      </p>
      <ol className="py-1">
        {stages.map((stage, index) => (
          <li key={stage.stage} className="min-w-0" aria-current={stage.status === "running" ? "step" : undefined}>
            <AgentCard
              stage={stage}
              step={index + 1}
              jobFinished={isTerminal(job.status)}
              last={index === stages.length - 1}
            />
          </li>
        ))}
      </ol>
    </section>
  );
}
