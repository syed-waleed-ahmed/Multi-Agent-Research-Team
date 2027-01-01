import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { UsageOut } from "../../lib/types";
import { QuotaCard } from "./QuotaCard";

function usage(overrides: Partial<UsageOut> = {}): UsageOut {
  return {
    jobs_this_hour: 0,
    jobs_per_ip_per_hour: 5,
    jobs_today: 0,
    jobs_per_ip_per_day: 10,
    global_jobs_today: 0,
    global_jobs_per_day: 20,
    active_jobs: 0,
    max_concurrent_jobs: 1,
    queued_jobs: 0,
    max_queued_jobs: 10,
    ...overrides,
  };
}

describe("QuotaCard", () => {
  it.each([
    ["the hour", { jobs_this_hour: 4, jobs_today: 4 }, "1 research run left for you"],
    ["the day", { jobs_this_hour: 0, jobs_today: 8 }, "2 research runs left for you"],
    ["the whole instance", { global_jobs_today: 20 }, "0 research runs left for you"],
  ])("counts the runs that %s still allows", (_limit, used, text) => {
    render(<QuotaCard usage={usage(used)} error={null} />);
    expect(screen.getByTestId("runs-left")).toHaveTextContent(text);
  });

  it("names the limit that stops the next run", () => {
    render(<QuotaCard usage={usage({ jobs_this_hour: 5, jobs_today: 5 })} error={null} />);
    expect(screen.getByText(/hourly limit/)).toBeInTheDocument();
  });
});
