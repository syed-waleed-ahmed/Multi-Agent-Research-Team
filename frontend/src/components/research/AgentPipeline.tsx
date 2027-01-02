import { useMemo } from "react";
import { cn } from "../../lib/cn";
import { jobStatusLabel, stageStatusLabel } from "../../lib/labels";
import { plannedQuestions } from "../../lib/jobState";
import { isTerminal, type AgentOut, type EventOut, type JobOut, type StageOut } from "../../lib/types";
import { sheetClasses } from "../ui/styles";
import { AgentCard } from "./AgentCard";

/** Sentence announced to screen readers whenever the pipeline state changes. */
function announcement(job: JobOut): string {
  if (job.status === "queued") {
    return job.queue_position ? `Waiting in the queue, position ${job.queue_position}.` : "Waiting in the queue.";
  }
  if (job.status === "running") {
    const parts = job.stages
      .filter((stage) => stage.status !== "pending")
      .map((stage) => `${stage.agent} ${stageStatusLabel(stage.status).toLowerCase()}`);
    return parts.length ? `${parts.join(". ")}.` : "Starting the first agent.";
  }
  if (job.status === "succeeded") return "All agents completed. The report is ready.";
  return `Research ${jobStatusLabel(job.status).toLowerCase()}.`;
}

/** What an agent does; an older run was made by agents that the server no longer describes. */
function taskOf(stage: StageOut, agents: readonly AgentOut[]): string | undefined {
  return agents.find((agent) => agent.stage === stage.stage && agent.name === stage.agent)?.task;
}

interface AgentPipelineProps {
  job: JobOut;
  /** The server's description of its team. */
  agents: readonly AgentOut[];
  events: readonly EventOut[];
}

/** The routing slip: the agents in hand-off order, each signed off as it finishes. */
export function AgentPipeline({ job, agents, events }: AgentPipelineProps) {
  const { stages } = job;
  const needed = stages.filter((stage) => stage.status !== "skipped").length;
  const finished = stages.filter((stage) => stage.status === "completed").length;
  const questions = useMemo(() => plannedQuestions(events), [events]);

  return (
    <section aria-labelledby="pipeline-heading" className={cn(sheetClasses, "print:hidden")}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-line px-4 py-3 sm:px-5">
        <h2 id="pipeline-heading" className="text-sm font-semibold">
          Agents
        </h2>
        <p className="text-sm text-fg-muted tabular-nums">
          {finished} of {needed} finished
        </p>
      </div>
      <p role="status" className="sr-only">
        {announcement(job)}
      </p>
      <ol className="py-1">
        {stages.map((stage, index) => (
          <li key={stage.stage} className="min-w-0" aria-current={stage.status === "running" ? "step" : undefined}>
            <AgentCard
              stage={stage}
              step={index + 1}
              task={taskOf(stage, agents)}
              jobFinished={isTerminal(job.status)}
              last={index === stages.length - 1}
            >
              {stage.stage === "planning" && questions.length > 0 && (
                <ol aria-label="Research questions" className="mt-2 list-decimal space-y-1 pl-5 text-sm leading-6 marker:text-accent">
                  {questions.map((question) => (
                    <li key={question} className="wrap-break-word">
                      {question}
                    </li>
                  ))}
                </ol>
              )}
            </AgentCard>
          </li>
        ))}
      </ol>
    </section>
  );
}
