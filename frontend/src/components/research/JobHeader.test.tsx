import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { JobOut } from "../../lib/types";
import { AgentPipeline } from "./AgentPipeline";
import { JobHeader } from "./JobHeader";

/** What a newer server could answer: every value from a list that may grow. */
const JOB = {
  id: "a".repeat(32),
  status: "timed_out",
  topic: "A topic",
  options: { depth: "exhaustive", report_style: "literature_review", model: "m", instructions: null },
  stages: [{ stage: "planning", agent: "Planner", status: "timed_out", started_at: null, finished_at: null, attempts: 0, searches: 0, pages: 0, llm_calls: 0 }],
  created_at: "2026-11-15T10:00:00Z",
  started_at: null,
  finished_at: null,
  queue_position: null,
  error: null,
} as unknown as JobOut;

describe("a run with values this page does not know", () => {
  it("shows their names in the header instead of crashing the page", () => {
    render(<JobHeader job={JOB} connection="closed" own={null} onCancel={() => undefined} cancelling={false} />);
    expect(screen.getByTestId("job-status")).toHaveTextContent("Timed out");
    expect(screen.getByText("Exhaustive")).toBeInTheDocument();
    expect(screen.getByText("Literature review")).toBeInTheDocument();
  });

  it("shows them in the pipeline too", () => {
    render(<AgentPipeline job={JOB} agents={[]} events={[]} />);
    expect(screen.getByRole("article", { name: "Planner" })).toBeInTheDocument();
  });
});
