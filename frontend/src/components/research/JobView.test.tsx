import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { JobView } from "./JobView";

function renderJob() {
  render(
    <MemoryRouter>
      <JobView jobId={"a".repeat(32)} meta={null} />
    </MemoryRouter>,
  );
}

/** The page title after the effects of the last render, which React runs in a later task. */
async function settledTitle() {
  await new Promise((resolve) => setTimeout(resolve, 10));
  return document.title;
}

describe("JobView when the job cannot be loaded", () => {
  it("says that an expired job is gone", async () => {
    const body = { error: { code: "not_found", message: "Research job not found." } };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 404 })));
    renderJob();
    expect(await screen.findByRole("heading", { name: "This research is no longer available" })).toBeInTheDocument();
    expect(await settledTitle()).toMatch(/^Research not found/);
  });

  it("does not call a job missing because the server could not be reached", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    renderJob();
    expect(await screen.findByRole("alert")).toHaveTextContent("Can't reach the server");
    expect(screen.getByRole("button", { name: "Try again" })).toBeEnabled();
    expect(await settledTitle()).toMatch(/^Research ·/);
  });
});
