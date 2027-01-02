import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { Workspace, agentCard, expectReport, jobStatus, startFromWorkspace } from "./helpers";

/**
 * The pictures of the documentation (`npm run screenshots`). The server of the tests is behind
 * them, so what the reports say is scripted. `SCREENSHOTS_DIR` writes them to another folder.
 */
const OUT = process.env.SCREENSHOTS_DIR ?? fileURLToPath(new URL("../../docs/screenshots/", import.meta.url));

test.use({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, colorScheme: "light" });
test.describe.configure({ timeout: 120_000 });

async function picture(page: Page, name: string): Promise<void> {
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: path.join(OUT, `${name}.png`) });
}

test("the landing page", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await picture(page, "landing");
});

test("a run with its agents at work", async ({ page }) => {
  await startFromWorkspace(page, "How do vector databases power retrieval-augmented generation?");
  await expect(agentCard(page, "Researcher")).toHaveAttribute("data-status", "running", { timeout: 20_000 });
  await expect(page.getByRole("list", { name: "Run events" })).toContainText("Read “Engineering blog post”");
  await picture(page, "workspace-running");
  await page.getByRole("button", { name: "Cancel run" }).click();
  await expect(jobStatus(page)).toHaveText("Cancelled");
});

test("the plan before a run", async ({ page }) => {
  await page.goto("/research/new");
  await page.getByLabel("Research topic").fill("HNSW or IVFFlat: which index suits a pgvector table?");
  await page.getByRole("button", { name: "Preview the plan" }).click();
  await expect(page.getByLabel("Question 2", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Start research" }).scrollIntoViewIfNeeded();
  await picture(page, "new-research");
});

test("a report, the overview and the analytics", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const project = await workspace.project("Search for the help centre", { objective: "Choose an index and its settings." });
  await workspace.run("Recall and speed of HNSW indexes", { project_id: project.id });
  await workspace.run("Filters in vector search", { project_id: project.id, report_style: "executive_brief" });
  const id = await workspace.run("Retrieval-augmented generation with vector databases", { depth: "standard" });

  await page.goto(`/research/${id}`);
  await expectReport(page);
  await page.getByRole("button", { name: "Evidence from source 2" }).first().click();
  await expect(page.getByTestId("evidence-inspector")).toBeVisible();
  await page.getByRole("region", { name: "Results" }).evaluate((results) => results.scrollIntoView());
  await picture(page, "report");

  await page.goto("/analytics");
  await expect(page.getByLabel("Runs in this period")).toBeVisible();
  await picture(page, "analytics");

  await workspace.start("Managed vector databases in Europe");
  await page.goto("/workspace");
  await expect(page.getByRole("list", { name: "In progress" })).toBeVisible();
  await picture(page, "overview");
});
