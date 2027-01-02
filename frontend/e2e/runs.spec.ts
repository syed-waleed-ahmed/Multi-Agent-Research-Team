import { expect, test } from "@playwright/test";
import { Workspace, jobStatus, notice, runRow, uniqueTopic } from "./helpers";

test("runs are found by topic, status and project", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const project = await workspace.project("Databases");
  const [indexes, brokers, outage] = ["Vector indexes", "Message brokers", "Edge caching [provider-down]"].map(uniqueTopic) as [
    string,
    string,
    string,
  ];
  await workspace.run(indexes, { project_id: project.id });
  await workspace.run(brokers);
  await workspace.run(outage);

  await page.goto("/research");
  const rows = page.getByTestId("run");
  await expect(rows).toHaveCount(3);
  await expect(page.getByRole("status").filter({ hasText: "3 runs" })).toBeVisible();

  await page.getByLabel("Search topics").fill("vector");
  await expect(rows).toHaveCount(1);
  await expect(runRow(page, indexes)).toBeVisible();
  // The filter is part of the address, so a reload and a link keep it.
  await expect(page).toHaveURL(/q=vector/);
  await page.reload();
  await expect(rows).toHaveCount(1);

  await page.getByLabel("Search topics").fill("nothing like it");
  await expect(page.getByText("No run matches")).toBeVisible();
  await page.getByRole("button", { name: "Show all runs" }).click();
  await expect(rows).toHaveCount(3);
  await expect(page.getByLabel("Search topics")).toHaveValue("");

  const show = page.getByRole("group", { name: "Show" });
  await show.getByRole("button", { name: "Failed" }).click();
  await expect(rows).toHaveCount(1);
  await expect(runRow(page, outage)).toContainText("AI provider unavailable");
  await show.getByRole("button", { name: "Completed" }).click();
  await expect(rows).toHaveCount(2);

  await page.getByLabel("Project").selectOption({ label: "Databases" });
  await expect(rows).toHaveCount(1);
  await expect(runRow(page, indexes)).toContainText("Databases");
  await page.getByLabel("Project").selectOption({ label: "Without a project" });
  await expect(runRow(page, brokers)).toBeVisible();
  await expect(rows).toHaveCount(1);
});

test("two runs are selected and compared", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const [older, newer, cancelled] = [uniqueTopic("Indexes, quick"), uniqueTopic("Indexes, standard"), uniqueTopic("Slow [slow]")];
  await workspace.run(older);
  await workspace.run(newer, { depth: "standard", instructions: "Write for managers." });
  await workspace.cancel(await workspace.start(cancelled));

  await page.goto("/research");
  const compare = page.getByRole("button", { name: "Compare" });
  await runRow(page, newer).getByRole("checkbox").check();
  await expect(page.getByText("1 selected")).toBeVisible();
  await expect(page.getByText("To compare, select two completed runs.")).toBeVisible();
  await expect(compare).toBeDisabled();
  await runRow(page, cancelled).getByRole("checkbox").check();
  await expect(compare).toBeDisabled();
  await runRow(page, cancelled).getByRole("checkbox").uncheck();
  await runRow(page, older).getByRole("checkbox").check();
  await compare.click();

  await expect(page).toHaveURL(/\/compare\?a=[0-9a-f]{32}&b=[0-9a-f]{32}$/);
  const table = page.getByRole("table");
  // The older run is the first one.
  await expect(table.getByRole("row", { name: /^Depth/ }).getByRole("cell")).toHaveText(["Quick", "Standard"]);
  await expect(table.getByRole("row", { name: /^Instructions/ }).getByRole("cell")).toHaveText(["None", "Write for managers."]);
  await expect(table.getByRole("row", { name: /^Statements confirmed/ }).getByRole("cell")).toHaveText(["7 of 7", "7 of 7"]);
  await expect(page.getByRole("region", { name: "Cited in both (2)" })).toContainText("The first report says");

  // Another pair can be chosen here; one run cannot be on both sides.
  const first = page.getByLabel("First run");
  await expect(first.locator("option", { hasText: newer })).toBeDisabled();
  await first.selectOption("");
  await expect(table).toHaveCount(0);
});

test("runs are deleted one by one and together", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const topics = ["First", "Second", "Third"].map(uniqueTopic) as [string, string, string];
  const ids: string[] = [];
  for (const topic of topics) ids.push(await workspace.run(topic));

  await page.goto("/research");
  await runRow(page, topics[0]).getByRole("checkbox").check();
  await runRow(page, topics[1]).getByRole("checkbox").check();
  await page.getByRole("button", { name: "Clear" }).click();
  await expect(page.getByText("3 runs")).toBeVisible();

  await runRow(page, topics[0]).getByRole("checkbox").check();
  await runRow(page, topics[1]).getByRole("checkbox").check();
  await page.getByRole("button", { name: "Delete" }).click();
  const dialog = page.getByRole("dialog", { name: "Delete 2 runs?" });
  await dialog.getByRole("button", { name: "Keep" }).click();
  await expect(page.getByTestId("run")).toHaveCount(3);
  await page.getByRole("button", { name: "Delete" }).click();
  await dialog.getByRole("button", { name: "Delete 2 runs" }).click();
  await expect(notice(page, "2 runs are deleted.")).toBeVisible();
  await expect(page.getByTestId("run")).toHaveCount(1);

  // The last one from its own page, which leads back to the list.
  await page.getByRole("link", { name: topics[2] }).click();
  await page.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("dialog", { name: "Delete run?" }).getByRole("button", { name: "Delete run" }).click();
  await expect(page).toHaveURL(/\/research$/);
  await expect(page.getByText("Nothing researched yet")).toBeVisible();
  for (const id of ids) expect((await request.get(`/api/v1/research/${id}`)).status()).toBe(404);
});

test("a run is pinned in the list and unpinned on its page", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const topic = uniqueTopic("Worth keeping");
  await workspace.run(topic);
  await workspace.run(uniqueTopic("Not worth keeping"));

  await page.goto("/research");
  const pin = runRow(page, topic).getByRole("button", { name: `Pin “${topic}”` });
  await expect(pin).toHaveAttribute("aria-pressed", "false");
  await pin.click();
  await expect(notice(page, "The run is pinned and will not be deleted.")).toBeVisible();
  await expect(pin).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("group", { name: "Show" }).getByRole("button", { name: "Pinned" }).click();
  await expect(page.getByTestId("run")).toHaveCount(1);

  await page.getByRole("link", { name: topic }).click();
  await expect(page.getByText("Pinned: it stays until you delete it.")).toBeVisible();
  await page.getByRole("button", { name: "Unpin" }).click();
  await expect(page.getByText(/It will be deleted on .+, unless you pin it\./)).toBeVisible();
  await expect(page.getByRole("button", { name: "Pin", exact: true })).toBeVisible();
});

test("a run that stopped goes on from the overview, without a new plan", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const topic = uniqueTopic("Managed control planes [stops-once]");
  await workspace.run(topic);

  await page.goto("/workspace");
  const stopped = page.getByRole("region", { name: "Stopped, can be continued" });
  await expect(stopped.getByTestId("run")).toContainText("AI provider unavailable");
  await stopped.getByRole("button", { name: "Continue" }).click();
  await expect(notice(page, "The run goes on where it stopped.")).toBeVisible();
  // The overview follows the run until it is finished.
  const recent = page.getByRole("list", { name: "Recent research" });
  await expect(recent.getByTestId("run")).toContainText("7 of 7 statements confirmed", { timeout: 20_000 });
  await expect(stopped).toHaveCount(0);

  await recent.getByRole("link", { name: topic }).click();
  await expect(jobStatus(page)).toHaveText("Completed");
  await page.getByRole("tab", { name: "Agents" }).click();
  await expect(page.getByRole("region", { name: "Activity log" })).toContainText("The run goes on where it stopped");
});

test("the settings of a run are the start of another one", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const topic = uniqueTopic("Once more, with changes");
  const id = await workspace.run(topic, { report_style: "tutorial", instructions: "For beginners." });
  await page.goto(`/research/${id}`);
  await page.getByRole("link", { name: "New run from this" }).click();
  await expect(page.getByLabel("Research topic")).toHaveValue(topic);
  await expect(page.getByLabel("Instructions")).toHaveValue("For beginners.");
  await expect(page.getByRole("radio", { name: /^Quick/ })).toBeChecked();
  await expect(page.getByRole("radio", { name: /^Tutorial/ })).toBeChecked();
});
