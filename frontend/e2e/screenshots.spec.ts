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

/** `scroll` moves the page so that no line of text is cut at an edge. */
async function picture(page: Page, name: string, scroll = 0): Promise<void> {
  await page.evaluate((top) => window.scrollTo(0, top), scroll);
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
  await startFromWorkspace(page, "Choosing an index for pgvector");
  await expect(agentCard(page, "Researcher")).toHaveAttribute("data-status", "running", { timeout: 20_000 });
  await expect(page.getByRole("list", { name: "Run events" })).toContainText("3 findings", { timeout: 20_000 });
  await picture(page, "workspace-running", 20);
  await page.getByRole("button", { name: "Cancel run" }).click();
  await expect(jobStatus(page)).toHaveText("Cancelled");
});

test("the plan before a run", async ({ page }) => {
  await page.goto("/research/new");
  await page.getByLabel("Research topic").fill("HNSW or IVFFlat: which index suits a pgvector table?");
  await page.getByRole("button", { name: "Preview the plan" }).click();
  await expect(page.getByLabel("Question 2", { exact: true })).toBeVisible();
  const searches = page.getByLabel("Web search");
  await searches.nth(0).fill("how vector databases search embeddings");
  await searches.nth(1).fill("pgvector HNSW IVFFlat build time recall");
  await searches.nth(1).blur();
  await picture(page, "new-research", 10_000);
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
  const tabs = page.getByRole("tablist");
  await picture(page, "report", await tabs.evaluate((list) => list.getBoundingClientRect().top + window.scrollY - 8));

  await workspace.start("Managed vector databases in Europe");
  await page.goto("/workspace");
  await expect(page.getByRole("list", { name: "In progress" })).toBeVisible();
  await picture(page, "overview");

  await workspace.run("A run without a provider [provider-down]");
  await page.goto("/analytics?days=7");
  await expect(page.getByLabel("Runs in this period")).toBeVisible();
  await picture(page, "analytics", 12);
});
