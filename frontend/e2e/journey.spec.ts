import { expect, test } from "@playwright/test";
import {
  AGENTS,
  JOB_URL,
  agentCard,
  expectReport,
  expectTeamFinished,
  jobStatus,
  runRow,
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

  // The report comes first. The page shows its title once, above the report.
  await expectReport(page);
  const report = page.getByRole("article", { name: "Report" });
  await expect(page.getByRole("heading", { name: topic })).toHaveCount(1);
  await expect(report.getByRole("heading", { name: "Key findings" })).toBeVisible();
  await expect(report).not.toContainText("Every cloud provider");
  await expect(report.getByRole("heading", { name: "Open questions" })).toBeVisible();
  await expect(report).toContainText("What an index costs at a billion rows");
  await expect(page.getByTestId("ephemeral-notice")).toContainText("may be cleared when the server restarts");

  // The fact check says what was confirmed and what was changed.
  const check = page.getByTestId("check-summary");
  await expect(check).toContainText("The fact-checker confirmed 7 of 7 statements");
  await expect(check).toContainText("Before that, 1 statement was corrected and 1 statement was removed.");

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

  // What each agent did, from real backend data.
  await expectTeamFinished(page);
  await expect(page.getByText("4 of 4 finished")).toBeVisible();
  await expect(agentCard(page, "Coder")).toContainText("Not needed");
  await expect(
    agentCard(page, "Planner").getByRole("list", { name: "Research questions" }).getByRole("listitem"),
  ).toHaveText(["How does a vector database find similar passages?", "Which index should be used?"]);
  const researcher = agentCard(page, "Researcher");
  const counter = (label: string) => researcher.getByText(label, { exact: true }).locator("xpath=following-sibling::dd");
  // Two questions and one more search for what the first pages left open.
  await expect(counter("Web searches")).toHaveText("3");
  await expect(counter("Pages read")).toHaveText("2");
  await expect(researcher.getByText("Took")).toBeVisible();
  await expect(agentCard(page, "Fact-checker")).toContainText("8 statements: 7 confirmed, 1 of them after a correction, 1 removed.");

  const timeline = page.getByRole("list", { name: "Run events" });
  await expect(timeline).toContainText("Searched “overview”");
  await expect(timeline).toContainText("Searched “best practices”");
  await expect(timeline).toContainText("Read “Official documentation”");
  await expect(timeline).toContainText("Could not read “A page behind a login”");
  await expect(timeline).toContainText("Report ready");

  // Keyboard navigation between tabs.
  await page.getByRole("tab", { name: "Agents" }).press("ArrowLeft");
  await expect(page.getByRole("tab", { name: "Methodology" })).toBeFocused();
  await page.getByRole("tab", { name: "Methodology" }).press("Home");
  await expect(page.getByRole("tab", { name: "Report" })).toBeFocused();
  await expect(page.getByRole("tab", { name: "Report" })).toHaveAttribute("aria-selected", "true");

  // Copy the report; the copy has its title.
  await page.getByRole("button", { name: "Copy report" }).click();
  await expect(page.getByRole("button", { name: "Copied" })).toBeVisible();
  const clipboard = await page.evaluate(() => navigator.clipboard.readText());
  expect(clipboard).toContain(`# ${topic}`);
  expect(clipboard).toContain("## Key findings");
  expect(clipboard).toContain("https://docs.example.org/guide");

  // Download Markdown and JSON.
  const markdown = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download Markdown" }).click();
  expect((await markdown).suggestedFilename()).toMatch(/^research-.+\.md$/);
  const json = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download JSON" }).click();
  expect((await json).suggestedFilename()).toMatch(/\.json$/);

  // The run is part of the workspace, on the overview and in the list.
  const jobUrl = page.url();
  const navigation = page.getByRole("navigation", { name: "Workspace" });
  await navigation.getByRole("link", { name: "Overview" }).click();
  await expect(page).toHaveURL(/\/workspace$/);
  await expect(page.getByRole("list", { name: "Recent research" }).getByTestId("run")).toHaveCount(1);
  await navigation.getByRole("link", { name: "Research" }).click();
  await expect(runRow(page, topic)).toContainText("7 of 7 statements confirmed");
  await page.getByRole("link", { name: topic }).click();
  await expect(page).toHaveURL(jobUrl);
  await expect(report).toBeVisible();

  expect(errors).toEqual([]);
});

test("a run is followed while it works", async ({ page }) => {
  await startFromWorkspace(page, uniqueTopic("Message brokers compared [slow]"));
  await expect(page.getByText("Live", { exact: true })).toBeVisible();
  await expect(agentCard(page, "Planner")).toHaveAttribute("data-status", "completed");
  await expect(agentCard(page, "Researcher")).toHaveAttribute("data-status", "running");
  await expect(agentCard(page, "Researcher")).toContainText("Elapsed");
  await expect(agentCard(page, "Writer")).toHaveAttribute("data-status", "pending");
  // The findings for a question are there before the agent has finished all of them.
  await expect(agentCard(page, "Researcher").getByRole("list", { name: "Findings by question" })).toContainText(
    "Question 1: 3 findings",
  );
  await page.getByRole("button", { name: "Cancel run" }).click();
  await expect(jobStatus(page)).toHaveText("Cancelled");
});

test("the Coder works when the plan asks for a code example", async ({ page }) => {
  await startFromWorkspace(page, uniqueTopic("Tuning ef_search in pgvector [code]"));
  await expectTeamFinished(page, { coder: "completed" });
  await expect(page.getByText("5 of 5 finished")).toBeVisible();
  await page.getByRole("tab", { name: "Report" }).click();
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

test("theme toggle persists the choice across reloads and layouts", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/about");
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.goto("/workspace");
  await expect(page.locator("html")).toHaveClass(/dark/);
  await expect(page.getByRole("button", { name: "Switch to light theme" })).toBeVisible();
});
