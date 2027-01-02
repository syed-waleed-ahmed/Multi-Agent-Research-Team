import { randomBytes } from "node:crypto";
import { expect, type APIRequestContext, type BrowserContext, type Locator, type Page } from "@playwright/test";
import type { JobCreated, JobOut, ProjectIn, ProjectOut, ResearchCreate } from "../src/lib/types";

export const JOB_URL = /\/research\/[0-9a-f]{32}$/;
const WORKSPACE_KEY = "mart:workspace-key:v1";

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

// --------------------------------------------------------------------------
// The workspace
// --------------------------------------------------------------------------
/** A workspace that is filled over the API, so that a test begins where its subject begins. */
export class Workspace {
  readonly key = randomBytes(32).toString("base64url");

  constructor(private readonly request: APIRequestContext) {}

  private get headers() {
    return { "X-Workspace-Key": this.key };
  }

  /** The browser of the test holds the key, unless the test has changed it since. */
  async openIn(context: BrowserContext): Promise<void> {
    await context.addInitScript(
      ([name, key]) => {
        if (window.localStorage.getItem(name) === null) window.localStorage.setItem(name, key);
      },
      [WORKSPACE_KEY, this.key] as const,
    );
  }

  /** Start a run and return its id. */
  async start(topic: string, options: Partial<ResearchCreate> = {}): Promise<string> {
    const response = await this.request.post("/api/v1/research", {
      headers: this.headers,
      data: { topic, depth: "quick", report_style: "technical_report", ...options },
    });
    expect(response.status(), await response.text()).toBe(202);
    return ((await response.json()) as JobCreated).id;
  }

  /** Start a run, wait until it is over and return its id. */
  async run(topic: string, options: Partial<ResearchCreate> = {}): Promise<string> {
    const id = await this.start(topic, options);
    await expect
      .poll(async () => ((await (await this.request.get(`/api/v1/research/${id}/status`)).json()) as JobOut).status, {
        intervals: [250],
        timeout: 30_000,
      })
      .toMatch(/succeeded|failed|cancelled/);
    return id;
  }

  async cancel(id: string): Promise<void> {
    await this.request.post(`/api/v1/research/${id}/cancel`, { headers: this.headers });
  }

  async project(name: string, settings: Partial<ProjectIn> = {}): Promise<ProjectOut> {
    const response = await this.request.post("/api/v1/projects", {
      headers: this.headers,
      data: {
        name,
        objective: null,
        instructions: null,
        depth: "standard",
        report_style: "technical_report",
        model: null,
        ...settings,
      },
    });
    expect(response.ok(), await response.text()).toBe(true);
    return (await response.json()) as ProjectOut;
  }
}

/** The key that the browser of this page holds. */
export function keyOf(page: Page): Promise<string | null> {
  return page.evaluate((name) => window.localStorage.getItem(name), WORKSPACE_KEY);
}

// --------------------------------------------------------------------------
// Screens
// --------------------------------------------------------------------------
export function agentCard(page: Page, name: AgentName): Locator {
  return page.getByRole("article", { name, exact: true });
}

export function jobStatus(page: Page): Locator {
  return page.getByTestId("job-status");
}

/** A run in a list. */
export function runRow(page: Page, topic: string): Locator {
  return page.getByTestId("run").filter({ has: page.getByRole("link", { name: topic, exact: true }) });
}

/** The confirmation at the bottom of the screen. */
export function notice(page: Page, text: string | RegExp): Locator {
  return page.getByRole("status").filter({ hasText: text }).last();
}

/** Write a topic into the form for a new run and start it. */
export async function startFromWorkspace(page: Page, topic: string): Promise<void> {
  await page.goto("/research/new");
  await page.getByLabel("Research topic").fill(topic);
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page).toHaveURL(JOB_URL);
  await expect(page.getByRole("heading", { level: 1, name: topic })).toBeVisible();
}

export async function expectReport(page: Page): Promise<void> {
  await expect(jobStatus(page)).toHaveText("Completed", { timeout: 30_000 });
  await expect(page.getByRole("article", { name: "Report" })).toBeVisible();
}

/** Open the tab with the agents of a finished run, and check that each has finished. */
export async function expectTeamFinished(page: Page, { coder = "skipped" } = {}): Promise<void> {
  await expect(jobStatus(page)).toHaveText("Completed", { timeout: 30_000 });
  await page.getByRole("tab", { name: "Agents" }).click();
  for (const name of AGENTS) {
    await expect(agentCard(page, name)).toHaveAttribute("data-status", name === "Coder" ? coder : "completed");
  }
}

/** True when the page can be scrolled sideways (a layout bug on small screens). */
export async function hasHorizontalOverflow(page: Page): Promise<boolean> {
  return page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
}
