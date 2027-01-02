import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { Workspace, expectReport, jobStatus, keyOf, notice, runRow, startFromWorkspace, uniqueTopic } from "./helpers";

test("an empty workspace says on every screen what will be there", async ({ page }) => {
  const expected = {
    "/workspace": "This is your workspace",
    "/research": "Nothing researched yet",
    "/projects": "No projects yet",
    "/sources": "No pages yet",
    "/compare": "Two finished runs are needed",
    "/analytics": "No runs in this period",
  };
  for (const [path, text] of Object.entries(expected)) {
    await page.goto(path);
    await expect(page.getByText(text)).toBeVisible();
  }
  await page.goto("/settings");
  await expect(page.getByText("The server has stored nothing under your key yet.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Delete workspace" })).toBeDisabled();
});

test("the recovery file opens the workspace in another browser", async ({ page, context, browser, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const topic = uniqueTopic("Known on two devices");
  await workspace.run(topic);

  await page.goto("/settings");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save recovery file" }).click();
  const file = await download;
  expect(file.suggestedFilename()).toBe("research-team-recovery.txt");
  await expect(notice(page, /recovery file is in your downloads/)).toBeVisible();
  const content = await readFile(await file.path());
  expect(content.toString()).toContain(workspace.key);

  const device = await browser.newContext();
  const second = await device.newPage();
  await second.goto("/settings");
  await second.getByRole("button", { name: "Open another workspace" }).click();
  const dialog = second.getByRole("dialog", { name: "Open another workspace" });
  // A text without a key is refused, and the open workspace stays.
  await dialog.getByLabel("Or paste the key").fill("not a key");
  await dialog.getByRole("button", { name: "Open workspace" }).click();
  await expect(dialog.getByText("There is no workspace key in this text.")).toBeVisible();
  await dialog.getByLabel("Recovery file").setInputFiles({
    name: "research-team-recovery.txt",
    mimeType: "text/plain",
    buffer: content,
  });
  await expect(notice(second, "The workspace is open in this browser.")).toBeVisible();
  expect(await keyOf(second)).toBe(workspace.key);

  await second.getByRole("navigation", { name: "Workspace" }).getByRole("link", { name: "Research" }).click();
  await second.getByRole("link", { name: topic }).click();
  await expectReport(second);
  // It is the same workspace, so the run can be changed here too.
  await expect(second.getByRole("button", { name: "Delete" })).toBeVisible();
  await device.close();
});

test("a deleted workspace is gone from the server, and the browser has a new one", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  await workspace.project("Gone in a moment");
  const id = await workspace.run(uniqueTopic("Gone in a moment"));

  await page.goto("/settings");
  await page.getByRole("button", { name: "Delete workspace" }).click();
  const dialog = page.getByRole("dialog", { name: "Delete the workspace?" });
  await dialog.getByRole("button", { name: "Keep" }).click();
  await expect(dialog).toBeHidden();
  await page.getByRole("button", { name: "Delete workspace" }).click();
  await dialog.getByRole("button", { name: "Delete everything" }).click();

  await expect(page).toHaveURL(/\/workspace$/);
  await expect(notice(page, "The workspace is deleted. This browser has a new, empty one.")).toBeVisible();
  await expect(page.getByText("This is your workspace")).toBeVisible();
  expect(await keyOf(page)).not.toBe(workspace.key);
  expect((await request.get(`/api/v1/research/${id}`)).status()).toBe(404);
});

test("the history of an older version is moved into the workspace once", async ({ page, request }) => {
  // Runs that were started before the workspace existed: the browser knows their owner tokens.
  const topic = uniqueTopic("Started with the old version");
  const response = await request.post("/api/v1/research", {
    data: { topic, depth: "quick", report_style: "technical_report" },
  });
  const job = (await response.json()) as { id: string; created_at: string; owner_token: string };
  const foreign = { id: "f".repeat(32), topic: "Read by link", created_at: job.created_at, owner_token: null };
  await page.addInitScript(
    (entries) => {
      if (window.localStorage.getItem("seeded")) return;
      window.localStorage.setItem("seeded", "yes");
      window.localStorage.setItem("mart:research-history:v1", JSON.stringify(entries));
    },
    [{ id: job.id, topic, created_at: job.created_at, owner_token: job.owner_token }, foreign],
  );
  const claims: string[] = [];
  page.on("request", (sent) => {
    if (sent.url().endsWith("/workspace/claim")) claims.push(sent.method());
  });

  await page.goto("/research");
  await expect(runRow(page, topic)).toBeVisible();
  // A report of somebody else cannot be moved; it stays listed in this browser until it is removed.
  const earlier = page.getByRole("region", { name: "Opened earlier in this browser" });
  await expect(earlier.getByRole("link")).toHaveText(["Read by link"]);
  await page.getByRole("link", { name: topic }).click();
  await expectReport(page);
  await expect(page.getByRole("button", { name: "Delete" })).toBeVisible();

  await page.goto("/research");
  await expect(runRow(page, topic)).toBeVisible();
  await earlier.getByRole("button", { name: "Remove “Read by link” from this list" }).click();
  await expect(earlier).toHaveCount(0);
  expect(claims).toEqual(["POST"]);
});

test("a shared link can be read by another visitor, but not changed", async ({ page, context, browser, baseURL }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin: baseURL });
  const topic = uniqueTopic("Shared with a colleague");
  await startFromWorkspace(page, topic);
  await expectReport(page);
  await page.getByRole("button", { name: "Copy link" }).click();
  await expect(notice(page, "The link is copied. Everybody who has it can read this run.")).toBeVisible();
  const link = await page.evaluate(() => navigator.clipboard.readText());

  const other = await browser.newContext();
  const visitor = await other.newPage();
  await visitor.goto(link);
  await expectReport(visitor);
  await expect(visitor.getByText("This run belongs to another workspace, so you can read it but not change it.")).toBeVisible();
  for (const name of ["Pin", "Move", "Delete"]) {
    await expect(visitor.getByRole("button", { name, exact: true })).toHaveCount(0);
  }
  await expect(visitor.getByRole("link", { name: "Download Markdown" })).toBeVisible();
  // It is not added to the workspace of the visitor.
  await visitor.goto("/research");
  await expect(visitor.getByText("Nothing researched yet")).toBeVisible();
  await other.close();
});

test("two tabs show the same workspace, also after one of them opens another", async ({ page, context, request }) => {
  const [mine, hers] = [new Workspace(request), new Workspace(request)];
  await mine.openIn(context);
  const [first, second] = [uniqueTopic("In my workspace"), uniqueTopic("In her workspace")];
  await mine.run(first);
  await hers.run(second);

  await page.goto("/research");
  await expect(runRow(page, first)).toBeVisible();
  const tab = await context.newPage();
  await tab.goto("/settings");

  // A run started in one tab is in the list of the other one once it is opened again.
  const third = uniqueTopic("Started in the second tab");
  await startFromWorkspace(tab, third);
  await expect(jobStatus(tab)).toHaveText("Completed");
  await page.getByRole("navigation", { name: "Workspace" }).getByRole("link", { name: "Overview" }).click();
  await expect(page.getByRole("link", { name: third })).toBeVisible();

  await tab.goto("/settings");
  await tab.getByRole("button", { name: "Open another workspace" }).click();
  await tab.getByLabel("Or paste the key").fill(hers.key);
  await tab.getByRole("button", { name: "Open workspace" }).click();
  await expect(notice(tab, "The workspace is open in this browser.")).toBeVisible();
  // The first tab follows without a reload, so nothing is written into the wrong workspace.
  await expect(page.getByRole("link", { name: second })).toBeVisible();
  await expect(page.getByRole("link", { name: first })).toHaveCount(0);
});

test("the pages of all runs are collected, filtered and lead back to the runs", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const topics = ["Recall and speed", "Recall and memory"].map(uniqueTopic) as [string, string];
  for (const topic of topics) await workspace.run(topic);

  await page.goto("/sources");
  const pages = page.getByRole("list", { name: "Pages" }).locator("> li");
  await expect(pages).toHaveCount(3);
  const guide = pages.filter({ hasText: "Official documentation" });
  await expect(guide).toContainText("Cited for 8 statements in 2 runs");
  await expect(pages.filter({ hasText: "A page behind a login" })).toContainText("Could not be read the last time: HTTP 403");
  // The state is in the address, so it follows the click a moment later.
  await page.getByLabel("Only cited pages").click();
  await expect(page.getByLabel("Only cited pages")).toBeChecked();
  await expect(pages).toHaveCount(2);
  await page.getByLabel("Kind of source").selectOption("documentation");
  await expect(pages).toHaveCount(1);
  await guide.locator("summary").click();
  await expect(guide.getByRole("link", { name: topics[0] })).toBeVisible();
  await guide.getByRole("link", { name: topics[1] }).click();
  await expect(page.getByRole("heading", { level: 1, name: topics[1] })).toBeVisible();
});

test("the figures are counted from the runs of the workspace", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  await workspace.run(uniqueTopic("Counted"));
  await workspace.run(uniqueTopic("Counted as well"));
  await workspace.run(uniqueTopic("Failed [provider-down]"));

  await page.goto("/analytics");
  const figure = (name: string) =>
    page.getByLabel("Runs in this period").getByText(name, { exact: true }).locator("xpath=..");
  await expect(figure("Runs")).toContainText("3");
  await expect(figure("Ended with a report")).toContainText("67%");
  await expect(figure("Ended with a report")).toContainText("2 of 3");
  await expect(page.getByRole("list", { name: "Statements after the fact check" })).toContainText("Confirmed12");
  await expect(page.getByRole("list", { name: "Why runs failed" })).toContainText("AI provider unavailable1");
  await page.getByText("As a table").click();
  await expect(page.getByRole("table", { name: "Runs by day" }).getByRole("row")).toHaveCount(2);
  await expect(page.getByRole("region", { name: "Figures by agent" }).getByRole("row", { name: /^Planner/ })).toContainText("3");

  await page.getByRole("button", { name: "7 days" }).click();
  await expect(page).toHaveURL(/days=7/);
  await expect(figure("Runs")).toContainText("3");
});
