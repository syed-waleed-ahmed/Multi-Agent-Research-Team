import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { MetaOut } from "../../lib/types";
import { ResearchForm } from "./ResearchForm";

const META = {
  models: [{ id: "m", provider: "groq", default: true }],
  limits: { max_topic_chars: 300, max_instructions_chars: 20 },
} as unknown as MetaOut;

function renderForm() {
  const start = vi.fn().mockResolvedValue(undefined);
  render(<ResearchForm meta={META} usage={null} starter={{ start, submitting: false, error: null, clearError: vi.fn() }} />);
  return start;
}

describe("ResearchForm", () => {
  it("moves to the first field that needs a correction", () => {
    const start = renderForm();
    const topic = screen.getByLabelText("Research topic");
    const instructions = screen.getByLabelText(/^Instructions/);

    fireEvent.change(instructions, { target: { value: "x".repeat(21) } });
    fireEvent.click(screen.getByRole("button", { name: "Start research" }));
    expect(topic).toHaveFocus();
    expect(topic).toHaveAccessibleDescription(/Enter at least 3 characters/);

    fireEvent.change(topic, { target: { value: "A real topic" } });
    fireEvent.click(screen.getByRole("button", { name: "Start research" }));
    expect(instructions).toHaveFocus();
    expect(start).not.toHaveBeenCalled();
  });
});
