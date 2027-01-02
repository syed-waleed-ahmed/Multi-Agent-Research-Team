import { expect, test } from "@playwright/test";
import { JOB_URL, Workspace, expectReport, notice, runRow, uniqueTopic } from "./helpers";

test("a project is created, and a run started in it takes over its settings", async ({ page }) => {
  await page.goto("/projects");
  await expect(page.getByText("No projects yet")).toBeVisible();
  await page.getByRole("button", { name: "New project" }).click();
  const dialog = page.getByRole("dialog", { name: "New project" });

  // A project needs a name.
  await dialog.getByRole("button", { name: "Create project" }).click();
  await expect(dialog.getByText("Give the project a name.")).toBeVisible();
  await dialog.getByLabel("Name").fill("Search for the help centre");
  await dialog.getByLabel("Objective").fill("Decide which index to use.");
  await dialog.getByLabel("Instructions").fill("Prefer open-source options.");
  await dialog.getByLabel("Depth").selectOption("quick");
  await dialog.getByLabel("Report style").selectOption("executive_brief");
  await dialog.getByRole("button", { name: "Create project" }).click();

  await expect(page).toHaveURL(/\/projects\/[0-9a-f]{32}$/);
  await expect(page.getByRole("heading", { level: 1, name: "Search for the help centre" })).toBeVisible();
  await expect(page.getByText("Decide which index to use.")).toBeVisible();
  await expect(page.getByText("No runs in this project yet")).toBeVisible();

  await page.getByRole("link", { name: "New research here" }).click();
  await expect(page.getByLabel("Project", { exact: true })).toHaveValue(/^[0-9a-f]{32}$/);
  await expect(page.getByLabel("Instructions")).toHaveValue("Prefer open-source options.");
  await expect(page.getByRole("radio", { name: /^Quick/ })).toBeChecked();
  await expect(page.getByRole("radio", { name: /^Executive brief/ })).toBeChecked();
  const topic = uniqueTopic("Index choice for a help centre");
  await page.getByLabel("Research topic").fill(topic);
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page).toHaveURL(JOB_URL);
  await expectReport(page);

  // From the run to its project, which lists it.
  await page.getByRole("link", { name: "Search for the help centre" }).click();
  await expect(runRow(page, topic)).toContainText("7 of 7 statements confirmed");
});

test("a run is moved into a project and out of it", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  await workspace.project("Kubernetes costs");
  const topic = uniqueTopic("Spot instances");
  const id = await workspace.run(topic);

  await page.goto(`/research/${id}`);
  await page.getByRole("button", { name: "Move" }).click();
  const dialog = page.getByRole("dialog", { name: "Move the run" });
  await dialog.getByLabel("Project").selectOption({ label: "Kubernetes costs" });
  await dialog.getByRole("button", { name: "Move", exact: true }).click();
  await expect(notice(page, "The run is in “Kubernetes costs” now.")).toBeVisible();
  await expect(page.getByText("In the project Kubernetes costs.")).toBeVisible();

  await page.goto("/projects");
  await expect(page.getByRole("listitem").filter({ hasText: "Kubernetes costs" })).toContainText("1 run");

  // Out of it again, from the list.
  await page.goto("/research");
  await runRow(page, topic).getByRole("checkbox").check();
  await page.getByRole("button", { name: "Move" }).click();
  await dialog.getByLabel("Project").selectOption({ label: "No project" });
  await dialog.getByRole("button", { name: "Move", exact: true }).click();
  await expect(notice(page, "The run is in no project now.")).toBeVisible();
  await expect(runRow(page, topic)).not.toContainText("Kubernetes costs");
});

test("a project is edited, duplicated, archived and opened again", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const project = await workspace.project("Old name", { instructions: "Be brief." });

  await page.goto(`/projects/${project.id}`);
  await page.getByRole("button", { name: "Edit" }).click();
  const dialog = page.getByRole("dialog", { name: "Edit project" });
  await dialog.getByLabel("Name").fill("New name");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "New name" })).toBeVisible();

  await page.getByRole("button", { name: "Archive" }).click();
  await expect(page.getByRole("button", { name: "Open again" })).toBeVisible();
  // An archived project is not offered for a new run.
  await page.goto("/research/new");
  await expect(page.getByLabel("Research topic")).toBeVisible();
  await expect(page.getByLabel("Project", { exact: true })).toHaveCount(0);
  await page.goto("/projects");
  await expect(page.getByRole("region", { name: "Archived" })).toContainText("New name");

  await page.goto(`/projects/${project.id}`);
  await page.getByRole("button", { name: "Open again" }).click();
  await expect(page.getByRole("button", { name: "Archive" })).toBeVisible();
  await page.getByRole("button", { name: "Duplicate" }).click();
  await expect(page).not.toHaveURL(new RegExp(project.id));
  await expect(page.getByRole("heading", { level: 1 })).toContainText("New name");
  await expect(page.getByText("Be brief.")).toBeVisible();
});

test("a project is deleted without its runs, and another one with them", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const first = await workspace.project("Keeps its runs");
  const second = await workspace.project("Takes its runs along");
  const [kept, gone] = [uniqueTopic("Kept run"), uniqueTopic("Deleted run")];
  await workspace.run(kept, { project_id: first.id });
  await workspace.run(gone, { project_id: second.id });

  await page.goto(`/projects/${first.id}`);
  await page.getByRole("button", { name: "Delete" }).click();
  const dialog = page.getByRole("dialog");
  // "Keep" changes nothing.
  await dialog.getByRole("button", { name: "Keep" }).click();
  await expect(dialog).toBeHidden();
  await page.getByRole("button", { name: "Delete" }).click();
  await dialog.getByRole("button", { name: "Delete project", exact: true }).click();
  await expect(page).toHaveURL(/\/projects$/);
  await expect(notice(page, "“Keeps its runs” is deleted.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Keeps its runs" })).toHaveCount(0);

  await page.getByRole("link", { name: "Takes its runs along" }).click();
  await page.getByRole("button", { name: "Delete" }).click();
  await dialog.getByLabel(/^Delete its run/).check();
  await dialog.getByRole("button", { name: "Delete project and runs" }).click();
  await expect(page.getByText("No projects yet")).toBeVisible();

  await page.goto("/research");
  await expect(runRow(page, kept)).toBeVisible();
  await expect(runRow(page, gone)).toHaveCount(0);
});

test("a project that is gone is not used for a run any more", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const project = await workspace.project("Short-lived");
  await page.goto(`/research/new?project=${project.id}`);
  const topic = uniqueTopic("Written while the project went");
  await page.getByLabel("Research topic").fill(topic);

  // Another tab deletes the project; this one comes back to what was written.
  const other = await context.newPage();
  await other.goto(`/projects/${project.id}`);
  await other.getByRole("button", { name: "Delete" }).click();
  await other.getByRole("dialog").getByRole("button", { name: "Delete project", exact: true }).click();
  await expect(other).toHaveURL(/\/projects$/);

  await page.reload();
  await expect(page.getByLabel("Research topic")).toHaveValue(topic);
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page).toHaveURL(JOB_URL);
});

test("the address of a project that does not exist is explained", async ({ page }) => {
  await page.goto(`/projects/${"0".repeat(32)}`);
  await expect(page.getByText("There is no such project")).toBeVisible();
  await page.getByRole("link", { name: "Your projects" }).click();
  await expect(page).toHaveURL(/\/projects$/);
});
