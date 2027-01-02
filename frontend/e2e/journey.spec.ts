import { expect, test } from "@playwright/test";
import {
  AGENTS,
  JOB_URL,
  agentCard,
  expectTeamFinished,
  jobStatus,
  startFromWorkspace,
  trackConsoleErrors,
  uniqueTopic,
} from "./helpers";

test("full journey: landing → live agents → report, evidence, sources, copy and download", async ({ page, context, baseURL }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin: baseURL });
  const errors = trackConsoleErrors(page);
  const topic = uniqueTopic("Vector databases for retrieval-augmented generation");

  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Research you can check, sentence by sentence" })).toBeVisible();
  await page.getByLabel("Research topic").fill(topic);
  await page.getByRole("button", { name: "Start research" }).click();

  // The landing page hands the topic to the workspace, which submits it.
  await expect(page).toHaveURL(JOB_URL);
  await expect(page.getByRole("heading", { level: 1, name: topic })).toBeVisible();

  // The agents finish one after the other, driven by real backend data.
  await expectTeamFinished(page);
  await expect(jobStatus(page)).toHaveText("Completed");
  await expect(page.getByText("4 of 4 finished")).toBeVisible();
  await expect(agentCard(page, "Coder")).toContainText("Not needed");
  const planner = agentCard(page, "Planner");
  await expect(planner.getByRole("list", { name: "Research questions" }).getByRole("listitem")).toHaveText([
    "How does a vector database find similar passages?",
    "Which index should be used?",
  ]);
  const researcher = agentCard(page, "Researcher");
  const counter = (label: string) => researcher.getByText(label).locator("xpath=following-sibling::dd");
  // Two questions and one more search for what the first pages left open.
  await expect(counter("Web searches")).toHaveText("3");
  await expect(counter("Pages read")).toHaveText("2");
  await expect(researcher.getByText("Took")).toBeVisible();

  // Activity timeline lists the real events.
  const timeline = page.getByRole("list", { name: "Run events" });
  await expect(timeline).toContainText("Searched “overview”");
  await expect(timeline).toContainText("Searched “best practices”");
  await expect(timeline).toContainText("Read “Official documentation”");
  await expect(timeline).toContainText("Could not read “A page behind a login”");
  await expect(timeline).toContainText("Report ready");

  // The fact check says what was confirmed and what was changed.
  const check = page.getByTestId("check-summary");
  await expect(check).toContainText("The fact-checker confirmed 7 of 7 statements");
  await expect(check).toContainText("Before that, 1 statement was corrected and 1 statement was removed.");

  // A number in the text opens the page at the quoted sentence and shows the words.
  const report = page.getByRole("article", { name: "Report" });
  await expect(report.getByRole("heading", { name: "Key findings" })).toBeVisible();
  const corrected = report.getByRole("listitem").filter({ hasText: "has a default of 40" }).first();
  const citation = corrected.getByRole("link").first();
  await expect(citation).toHaveAttribute("href", /^https:\/\/docs\.example\.org\/guide#:~:text=/);
  await expect(citation).toHaveAttribute("title", /The setting ef_search has a default of 40\./);
  await expect(citation).toHaveAttribute("rel", "noopener noreferrer nofollow");
  await expect(citation).toHaveAttribute("target", "_blank");
  await expect(report).not.toContainText("Every cloud provider");
  await expect(report.getByRole("heading", { name: "Open questions" })).toBeVisible();
  await expect(report).toContainText("What an index costs at a billion rows");

  await expect(page.getByText("Groq", { exact: false }).first()).toBeVisible();
  await expect(page.getByTestId("ephemeral-notice")).toContainText("may be cleared when the server restarts");

  // From the summary to the statements, with the focus.
  await check.getByRole("button", { name: "Statements and quotes" }).click();
  await expect(page.getByRole("tab", { name: "Evidence (8)" })).toBeFocused();
  const evidence = page.getByRole("tabpanel", { name: /^Evidence/ });
  await expect(evidence.locator("[data-outcome]")).toHaveCount(8);
  await expect(evidence).toContainText("What an index costs at a billion rows");
  const filter = evidence.getByRole("group", { name: "Show statements" });
  await filter.getByRole("button", { name: /^Corrected/ }).click();
  const shown = evidence.locator("[data-outcome]");
  await expect(shown).toHaveCount(1);
  await expect(shown).toContainText("First version: “ef_search has a default of 400");
  await expect(shown.getByRole("list", { name: "Quotes" })).toContainText("The setting ef_search has a default of 40.");
  await filter.getByRole("button", { name: /^Removed/ }).click();
  await expect(shown).toContainText("Every cloud provider recommends HNSW");

  // Sources: cited, read and closed pages.
  await page.getByRole("tab", { name: /^Sources/ }).click();
  const sources = page.getByRole("tabpanel", { name: /^Sources/ });
  const cited = sources.getByRole("region", { name: "Cited in the report" });
  await expect(cited.getByRole("link", { name: /Official documentation/ })).toBeVisible();
  await expect(cited).toContainText("docs.example.org");
  await expect(cited.getByRole("link", { name: /Engineering blog post/ })).toBeVisible();
  await expect(sources.getByRole("region", { name: "Could not be read" })).toContainText("HTTP 403");
  await expect(sources.getByRole("region", { name: "Web searches" }).getByRole("listitem")).toHaveCount(3);

  await page.getByRole("tab", { name: "Methodology" }).click();
  await expect(page.getByRole("tabpanel", { name: "Methodology" })).toContainText("How this report was made");

  // Keyboard navigation between tabs.
  await page.getByRole("tab", { name: "Methodology" }).press("Home");
  await expect(page.getByRole("tab", { name: "Report" })).toBeFocused();
  await expect(page.getByRole("tab", { name: "Report" })).toHaveAttribute("aria-selected", "true");

  // Copy the report.
  await page.getByRole("button", { name: "Copy report" }).click();
  await expect(page.getByRole("button", { name: "Copied" })).toBeVisible();
  const clipboard = await page.evaluate(() => navigator.clipboard.readText());
  expect(clipboard).toContain("## Key findings");
  expect(clipboard).toContain("https://docs.example.org/guide");

  // Download Markdown and JSON.
  const markdown = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download Markdown" }).click();
  expect((await markdown).suggestedFilename()).toMatch(/^research-.+\.md$/);
  const json = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download JSON" }).click();
  expect((await json).suggestedFilename()).toMatch(/\.json$/);

  // The run is remembered in this browser and can be reopened.
  const jobUrl = page.url();
  await page.getByRole("link", { name: "New research" }).first().click();
  await expect(page).toHaveURL(/\/research$/);
  const history = page.getByRole("region", { name: /Your recent research/ });
  // Plain-text match: no hand-built RegExp from user-provided text.
  await history.getByRole("link", { name: topic }).click();
  await expect(page).toHaveURL(jobUrl);
  await expect(page.getByRole("article", { name: "Report" })).toBeVisible();

  expect(errors).toEqual([]);
});

test("the Coder works when the plan asks for a code example", async ({ page }) => {
  await startFromWorkspace(page, uniqueTopic("Tuning ef_search in pgvector [code]"));
  await expectTeamFinished(page, { coder: "completed" });
  await expect(page.getByText("5 of 5 finished")).toBeVisible();
  const report = page.getByRole("article", { name: "Report" });
  await expect(report.locator("code.hljs.language-python")).toContainText("SET hnsw.ef_search = 100;");
});

test("the public pages name the agents that the server runs", async ({ page, request }) => {
  const meta = (await (await request.get("/api/v1/meta")).json()) as { agents: { name: string }[] };
  expect(meta.agents.map((agent) => agent.name)).toEqual([...AGENTS]);
  for (const path of ["/", "/about"]) {
    await page.goto(path);
    for (const name of AGENTS) {
      await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
    }
  }
});

test("theme toggle persists the choice across reloads", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/about");
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await expect(page.getByRole("button", { name: "Switch to light theme" })).toBeVisible();
});
