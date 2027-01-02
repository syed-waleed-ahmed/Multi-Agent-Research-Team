import { ChevronRight } from "lucide-react";
import { useMemo, type ReactNode } from "react";
import { cn } from "../../lib/cn";
import { formatPublished } from "../../lib/format";
import { jobStatusLabel, stageStatusLabel } from "../../lib/labels";
import { questionProgress, type QuestionProgress } from "../../lib/jobState";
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

function PlannedQuestions({ questions }: { questions: readonly QuestionProgress[] }) {
  return (
    <ol aria-label="Research questions" className="mt-2 list-decimal space-y-1 pl-5 text-sm leading-6 marker:text-accent">
      {questions.map(({ text }) => (
        <li key={text} className="wrap-break-word">
          {text}
        </li>
      ))}
    </ol>
  );
}

const findings = (count: number) => `${count} ${count === 1 ? "finding" : "findings"}`;

/** What the Researcher has for each question, as soon as it has it. */
function QuestionFindings({ questions }: { questions: readonly QuestionProgress[] }) {
  return (
    <ol aria-label="Findings by question" className="mt-2 space-y-1.5 text-sm leading-6">
      {questions.map(({ text, answered, statements, reused, missing }, index) => (
        <li key={text}>
          <details className="group">
            <summary className="flex cursor-pointer list-none gap-1.5 rounded-[3px] hover:text-accent [&::-webkit-details-marker]:hidden">
              <ChevronRight
                aria-hidden="true"
                className="mt-1 size-4 shrink-0 text-fg-muted transition-transform group-open:rotate-90"
              />
              <span>
                Question {index + 1}:{" "}
                {answered ? (
                  <>
                    <span className="font-semibold">{findings(statements.length)}</span>
                    {reused.length > 0 && `, and ${reused.length} from earlier runs`}
                  </>
                ) : (
                  <>
                    <span className="font-semibold">{findings(reused.length)}</span> from earlier runs
                  </>
                )}
                {missing && <span className="text-fg-muted">, something stays open</span>}
              </span>
            </summary>
            <div className="mt-1 mb-2 space-y-1.5 pl-5.5">
              {statements.length > 0 && (
                <ul className="list-disc space-y-1 pl-4 text-fg-muted marker:text-line-strong">
                  {statements.map((statement) => (
                    <li key={statement} className="wrap-break-word">
                      {statement}
                    </li>
                  ))}
                </ul>
              )}
              {reused.length > 0 && (
                <ul aria-label="Findings of earlier runs" className="list-disc space-y-1 pl-4 text-fg-muted marker:text-line-strong">
                  {reused.map(({ statement, foundOn }) => (
                    <li key={statement} className="wrap-break-word">
                      {statement}
                      {foundOn && <span className="text-fg-subtle"> (found on {formatPublished(foundOn)})</span>}
                    </li>
                  ))}
                </ul>
              )}
              {missing && (
                <p className="wrap-break-word text-fg-muted">
                  <span className="font-semibold text-fg">Not answered by the pages:</span> {missing}
                </p>
              )}
            </div>
          </details>
        </li>
      ))}
    </ol>
  );
}

interface AgentPipelineProps {
  job: JobOut;
  /** The server's description of its team. */
  agents: readonly AgentOut[];
  events: readonly EventOut[];
  /** What an agent handed over, by stage, once the run is finished. */
  outputs?: Readonly<Record<string, ReactNode>>;
}

/** The routing slip: the agents in hand-off order, each signed off as it finishes. */
export function AgentPipeline({ job, agents, events, outputs = {} }: AgentPipelineProps) {
  const { stages } = job;
  const needed = stages.filter((stage) => stage.status !== "skipped").length;
  const finished = stages.filter((stage) => stage.status === "completed").length;
  const questions = useMemo(() => questionProgress(events), [events]);
  const answered = questions.filter((question) => question.answered || question.reused.length > 0);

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
              lastSign={events.at(-1)?.timestamp}
            >
              {stage.stage === "planning" && questions.length > 0 && <PlannedQuestions questions={questions} />}
              {stage.stage === "research" && answered.length > 0 && <QuestionFindings questions={answered} />}
              {outputs[stage.stage] && <p className="mt-2 text-sm leading-6">{outputs[stage.stage]}</p>}
            </AgentCard>
          </li>
        ))}
      </ol>
    </section>
  );
}
