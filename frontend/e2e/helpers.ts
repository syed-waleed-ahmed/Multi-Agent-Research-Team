import { expect, type Page } from "@playwright/test";

export const JOB_URL = /\/research\/[0-9a-f]{32}$/;

export const AGENTS = ["Planner", "Researcher", "Coder", "Writer", "Fact-checker"] as const;
export type AgentName = (typeof AGENTS)[number];

/** A topic that is unique per test run, so the server never returns an older active job. */
export function uniqueTopic(base: string): string {
  return `${base} (${Date.now().toString(36)})`;
}

/** Collect console errors and uncaught exceptions for the lifetime of the page. */
export function trackConsoleErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  return errors;
}

export function agentCard(page: Page, name: AgentName) {
  return page.getByRole("article", { name });
}

export function jobStatus(page: Page) {
  return page.getByTestId("job-status");
}

/** Submit a topic from the workspace form and wait for the job page. */
export async function startFromWorkspace(page: Page, topic: string): Promise<void> {
  await page.goto("/research");
  await page.getByLabel("Research topic").fill(topic);
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page).toHaveURL(JOB_URL);
  await expect(page.getByRole("heading", { level: 1, name: topic })).toBeVisible();
}

/** Every agent has finished. The Coder only works when the plan asks for a code example. */
export async function expectTeamFinished(page: Page, { coder = "skipped" } = {}): Promise<void> {
  for (const name of AGENTS) {
    await expect(agentCard(page, name)).toHaveAttribute("data-status", name === "Coder" ? coder : "completed");
  }
}

/** True when the page can be scrolled sideways (a layout bug on small screens). */
export async function hasHorizontalOverflow(page: Page): Promise<boolean> {
  return page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
}
