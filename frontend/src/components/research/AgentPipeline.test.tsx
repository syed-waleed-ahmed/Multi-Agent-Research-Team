import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { AgentOut, EventOut, JobOut, StageOut, StageStatus } from "../../lib/types";
import { AgentPipeline } from "./AgentPipeline";

const AGENTS: AgentOut[] = [
  { stage: "planning", name: "Planner", task: "Splits the topic.", optional: false },
  { stage: "research", name: "Researcher", task: "Picks sentences.", optional: false },
  { stage: "coding", name: "Coder", task: "Writes an example.", optional: true },
];

function stage(name: string, agent: string, status: StageStatus): StageOut {
  return { stage: name, agent, status, started_at: null, finished_at: null, attempts: 0, searches: 0, pages: 0, llm_calls: 0, tokens: 0, seconds_before: 0 };
}

function job(status: JobOut["status"], stages: StageOut[]): JobOut {
  return { id: "a", status, topic: "T", stages, queue_position: null } as unknown as JobOut;
}

describe("AgentPipeline", () => {
  it("shows each agent's task and the questions of the plan", () => {
    const planned = {
      id: 1,
      type: "stage_completed",
      stage: "planning",
      message: "",
      data: { questions: ["What is it?", "When does it fail?"] },
      timestamp: "2027-01-01T00:00:00Z",
    } satisfies EventOut;
    render(
      <AgentPipeline
        job={job("running", [stage("planning", "Planner", "completed"), stage("research", "Researcher", "running")])}
        agents={AGENTS}
        events={[planned]}
      />,
    );
    const planner = screen.getByRole("article", { name: "Planner" });
    expect(planner).toHaveTextContent("Splits the topic.");
    const questions = within(planner).getByRole("list", { name: "Research questions" });
    expect(within(questions).getAllByRole("listitem")).toHaveLength(2);
    expect(within(screen.getByRole("article", { name: "Researcher" })).queryByRole("list")).not.toBeInTheDocument();
  });

  it("shows what the Researcher has for each question while it still works", () => {
    const event = (id: number, type: string, data: Record<string, unknown>): EventOut => ({
      id, type, stage: null, message: "", data, timestamp: "2027-01-01T00:00:00Z",
    });
    const stages = [stage("planning", "Planner", "completed"), stage("research", "Researcher", "running")];
    render(
      <AgentPipeline
        job={job("running", stages)}
        agents={AGENTS}
        events={[
          event(1, "stage_completed", { questions: ["What is it?", "When does it fail?"] }),
          event(2, "findings", { question: 0, statements: ["It is a filter."], missing: "Who uses it" }),
        ]}
      />,
    );
    const findings = within(screen.getByRole("article", { name: "Researcher" })).getByRole("list", {
      name: "Findings by question",
    });
    expect(findings).toHaveTextContent("Question 1: 1 finding, something stays open");
    expect(findings).toHaveTextContent("It is a filter.");
    expect(findings).not.toHaveTextContent("Question 2");
  });

  it("does not count an agent that is not needed", () => {
    const stages = [stage("planning", "Planner", "completed"), stage("coding", "Coder", "skipped")];
    render(<AgentPipeline job={job("succeeded", stages)} agents={AGENTS} events={[]} />);
    expect(screen.getByText("1 of 1 finished")).toBeInTheDocument();
  });

  it("does not describe the agents of an older version as those of today", () => {
    const stages = [stage("research", "Research Agent", "completed"), stage("synthesis", "Manager Agent", "completed")];
    render(<AgentPipeline job={job("succeeded", stages)} agents={AGENTS} events={[]} />);
    expect(screen.getByRole("article", { name: "Manager Agent" })).toBeInTheDocument();
    expect(screen.queryByText("Picks sentences.")).not.toBeInTheDocument();
  });
});
