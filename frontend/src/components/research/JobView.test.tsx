import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InWorkspace } from "../../test/workspace";
import { JobView } from "./JobView";

function renderJob() {
  render(
    <InWorkspace>
      <JobView jobId={"a".repeat(32)} meta={null} />
    </InWorkspace>,
  );
}

/** The page title after the effects of the last render, which React runs in a later task. */
async function settledTitle() {
  await new Promise((resolve) => setTimeout(resolve, 10));
  return document.title;
}

afterEach(() => {
  vi.useRealTimers();
});

describe("JobView when the job cannot be loaded", () => {
  it("says that an expired job is gone", async () => {
    const body = { error: { code: "not_found", message: "Research job not found." } };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 404 })));
    renderJob();
    expect(await screen.findByRole("heading", { name: "This research is no longer available" })).toBeInTheDocument();
    expect(await settledTitle()).toMatch(/^Research not found/);
  });

  it("does not call a job missing because the server could not be reached", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    renderJob();
    await act(() => vi.advanceTimersByTimeAsync(120_000));
    expect(screen.getByRole("alert")).toHaveTextContent("Can't reach the server");
    expect(screen.getByRole("button", { name: "Try again" })).toBeEnabled();
    expect(document.title).toMatch(/^Research ·/);
  });

  it("keeps trying while a sleeping server wakes up", async () => {
    vi.useFakeTimers();
    const gone = { error: { code: "not_found", message: "Research job not found." } };
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(new Response("Bad gateway", { status: 502 }))
      .mockResolvedValue(new Response(JSON.stringify(gone), { status: 404 }));
    vi.stubGlobal("fetch", fetch);
    renderJob();
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("The server is not answering yet");

    await act(() => vi.advanceTimersByTimeAsync(5_000));
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("heading", { name: "This research is no longer available" })).toBeInTheDocument();
  });
});
