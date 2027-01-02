import { expect, test } from "@playwright/test";
import { JOB_URL, Workspace, agentCard, expectReport, uniqueTopic } from "./helpers";

test("further questions continue a finished run, and the earlier report stays", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const topic = uniqueTopic("Vector indexes");
  const earlier = await workspace.run(topic);

  await page.goto(`/research/${earlier}`);
  await expectReport(page);
  await page.getByRole("link", { name: "Ask further questions" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Ask further questions" })).toBeVisible();
  await expect(page.getByLabel("Research topic")).toHaveValue(topic);
  // Without a question there is nothing to research.
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByRole("textbox", { name: "Question 1" })).toBeFocused();
  await page.getByRole("textbox", { name: "Question 1" }).fill("When is a filter a problem?");
  await page.getByRole("button", { name: "Start research" }).click();

  await expect(page).not.toHaveURL(new RegExp(earlier));
  await expect(page).toHaveURL(JOB_URL);
  await expectReport(page);
  await expect(page.getByText(/^Continues .* with further questions\.$/)).toBeVisible();
  await page.getByRole("tab", { name: /^Evidence/ }).click();
  const evidence = page.getByRole("tabpanel", { name: /^Evidence/ });
  await expect(evidence).toContainText("When is a filter a problem?");
  await expect(evidence).toContainText("asked in the earlier run of");
  await page.getByRole("tab", { name: "Agents" }).click();
  await expect(agentCard(page, "Researcher")).toContainText("from earlier runs");

  await page.getByRole("link", { name: topic, exact: true }).first().click();
  await expect(page).toHaveURL(new RegExp(earlier));
  await expectReport(page);
});

test("a run uses findings of earlier runs only if the team says so", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  await workspace.run(uniqueTopic("Vector databases"));

  await page.goto("/team");
  const form = page.getByRole("form", { name: "Team" });
  await form.getByLabel("Use findings of earlier runs").check();
  await form.getByRole("button", { name: "Save" }).click();
  await expect(form.getByRole("status")).toHaveText("Saved.");

  await page.goto("/research/new");
  await expect(page.locator("summary", { hasText: "Team for this run" })).toContainText("findings of earlier runs");
  await page.getByLabel("Research topic").fill(uniqueTopic("Vector databases once more"));
  // An old finding is offered only if it has the words of the search.
  await page.getByRole("button", { name: "Preview the plan" }).click();
  await page.getByLabel("Web search").first().fill("default of ef_search");
  await page.getByRole("button", { name: "Start research" }).click();
  await expectReport(page);
  await page.getByRole("tab", { name: "Agents" }).click();
  await expect(agentCard(page, "Researcher")).toContainText("from earlier runs");
});
