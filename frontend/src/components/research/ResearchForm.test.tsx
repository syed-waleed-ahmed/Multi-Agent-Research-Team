import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EMPTY_DRAFT, STANDARD_TEAM, type ResearchDraft } from "../../lib/draft";
import type { MetaOut, Plan, ProjectOut, Team } from "../../lib/types";
import { loaded } from "../../test/workspace";
import { ResearchForm } from "./ResearchForm";

const META = {
  agents: [{ stage: "research", name: "Researcher", task: "Reads pages.", optional: false }],
  models: [{ id: "m", provider: "groq", default: true }],
  depth_limits: [
    { id: "standard", questions: 2, pages: 8, papers: 4 },
    { id: "quick", questions: 2, pages: 4, papers: 0 },
  ],
  limits: { max_topic_chars: 300, max_instructions_chars: 20, plans_per_ip_per_hour: 10 },
} as unknown as MetaOut;

function renderForm({ team = STANDARD_TEAM, initial = {}, projects = [] }: {
  team?: Team;
  initial?: Partial<ResearchDraft>;
  projects?: ProjectOut[];
} = {}) {
  const start = vi.fn().mockResolvedValue(true);
  const onDraft = vi.fn();
  render(
    <ResearchForm
      meta={META}
      usage={null}
      starter={{ start, submitting: false, error: null }}
      projects={projects}
      savedTeam={loaded(team)}
      initial={{ ...EMPTY_DRAFT, ...initial }}
      onDraft={onDraft}
    />,
  );
  return { start, onDraft };
}

const submit = () => fireEvent.click(screen.getByRole("button", { name: "Start research" }));
const type = (label: RegExp | string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

afterEach(() => vi.unstubAllGlobals());

describe("ResearchForm", () => {
  it("sends further questions with the run that they continue", () => {
    const plan: Plan = { questions: [{ text: "", query: "", asked_by: "" }], code: false };
    const { start } = renderForm({ initial: { topic: "Vectors", plan, continues: { id: "a", topic: "Vectors" } } });
    expect(screen.getByRole("heading", { name: "Further questions" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /plan/i })).not.toBeInTheDocument();
    submit();
    expect(start).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Question 1")).toHaveFocus();
    type("Question 1", "And the cost?");
    submit();
    expect(start).toHaveBeenCalledWith(
      expect.objectContaining({
        continues: "a",
        plan: { code: false, questions: [{ text: "And the cost?", query: "And the cost?", asked_by: "" }] },
      }),
    );
  });

  it("offers a search for papers only where the server has one", () => {
    const plan: Plan = { questions: [{ text: "Which?", query: "which", asked_by: "" }], code: false };
    const { start } = renderForm({ initial: { topic: "Vectors", plan, plannedFor: "Vectors" } });
    fireEvent.click(screen.getByLabelText("Search for papers too"));
    submit();
    expect(start).toHaveBeenCalledWith(expect.objectContaining({ plan: expect.objectContaining({ papers: true }) as Plan }));
    fireEvent.click(screen.getByRole("radio", { name: /Quick/ }));
    expect(screen.queryByLabelText("Search for papers too")).not.toBeInTheDocument();
  });

  it("can use the findings of earlier runs", () => {
    const { start } = renderForm({ initial: { topic: "Vectors" } });
    fireEvent.click(screen.getByLabelText("Use findings of earlier runs"));
    submit();
    expect(start).toHaveBeenCalledWith(expect.objectContaining({ team: { ...STANDARD_TEAM, memory: true } }));
  });

  it("moves to the first field that needs a correction", () => {
    const { start } = renderForm();
    type(/^Instructions/, "x".repeat(21));
    submit();
    const topic = screen.getByLabelText("Research topic");
    expect(topic).toHaveFocus();
    expect(topic).toHaveAccessibleDescription(/Enter at least 3 characters/);

    type("Research topic", "A real topic");
    submit();
    expect(screen.getByLabelText(/^Instructions/)).toHaveFocus();
    expect(start).not.toHaveBeenCalled();
  });

  it("opens the team to show an error in it", () => {
    const { start } = renderForm({ initial: { topic: "A real topic" } });
    type(/^Use only these sites/, "not a site");
    submit();
    const sites = screen.getByLabelText(/^Use only these sites/);
    expect(sites.closest("details")).toHaveAttribute("open");
    expect(sites).toHaveFocus();
    expect(start).not.toHaveBeenCalled();
  });

  it("starts with the saved team, and with nothing if that is the standard one", () => {
    const team = { ...STANDARD_TEAM, writer_note: "Short sentences." };
    const { start } = renderForm({ team, initial: { topic: " A real topic " } });
    submit();
    expect(start).toHaveBeenCalledWith({
      topic: "A real topic",
      instructions: null,
      depth: "standard",
      report_style: "technical_report",
      model: "m",
      project_id: null,
      plan: null,
      team,
    });
  });

  it("fills in what a project says, but not over instructions that are written already", () => {
    const project = {
      id: "p", name: "Security", instructions: "For beginners.", depth: "deep", report_style: "tutorial", model: null,
    } as ProjectOut;
    const { onDraft } = renderForm({ projects: [project], initial: { topic: "A real topic" } });
    type("Project", "p");
    expect(onDraft).toHaveBeenLastCalledWith(
      expect.objectContaining({ projectId: "p", instructions: "For beginners.", depth: "deep", style: "tutorial" }),
    );
    type(/^Instructions/, "Mine");
    type("Project", "");
    type("Project", "p");
    expect(screen.getByLabelText(/^Instructions/)).toHaveValue("Mine");
  });

  it("shows the plan before the run, takes changes, and starts with them", async () => {
    const plan: Plan = { code: false, questions: [{ text: "What is it?", query: "what", asked_by: "" }] };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(plan), { status: 200 })));
    const { start } = renderForm({ initial: { topic: "A real topic" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Preview the plan" }));
      await Promise.resolve();
    });
    expect(await screen.findByLabelText("Question 1")).toHaveValue("What is it?");

    fireEvent.click(screen.getByRole("button", { name: "Add a question" }));
    expect(screen.getByRole("button", { name: "2 questions are the most at this depth" })).toBeDisabled();
    submit();
    expect(screen.getByLabelText("Question 2")).toHaveFocus();
    expect(start).not.toHaveBeenCalled();

    type("Question 2", "When does it fail?");
    submit();
    expect(start).toHaveBeenCalledWith(
      expect.objectContaining({
        plan: {
          code: false,
          questions: [
            { text: "What is it?", query: "what", asked_by: "" },
            { text: "When does it fail?", query: "When does it fail?", asked_by: "" },
          ],
        },
      }),
    );

    type("Research topic", "Another topic");
    expect(screen.getByText("The topic has changed since this plan was made.")).toBeInTheDocument();
  });
});
