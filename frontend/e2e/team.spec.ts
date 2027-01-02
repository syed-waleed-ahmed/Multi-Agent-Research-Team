import { expect, test } from "@playwright/test";
import { agentCard, expectTeamFinished, notice, startFromWorkspace, uniqueTopic } from "./helpers";

test("a saved team is used by the next run", async ({ page }) => {
  await page.goto("/team");
  const form = page.getByRole("form", { name: "Team" });
  await expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
  await form.getByRole("button", { name: "Add a Researcher" }).click();
  // A Researcher needs a name and something to look for.
  await form.getByRole("button", { name: "Save" }).click();
  await expect(form.getByText("Give it a name.")).toBeVisible();
  await form.getByLabel("Name").fill("Skeptic");
  await form.getByLabel("Looks for").fill("risks and what critics say");
  await form.getByLabel("Use only these sites").fill("https://docs.example.org/start");
  await form.getByLabel("Write a code example").selectOption("always");
  await expect(form.getByRole("status")).toHaveText("Not saved yet.");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(notice(page, "The team is saved. New runs start with it.")).toBeVisible();
  await expect(form.getByRole("status")).toHaveText("Saved.");
  // The server keeps the name of the site.
  await expect(form.getByLabel("Use only these sites")).toHaveValue("docs.example.org");

  // The form for a new run says how the team differs, and the run works with it.
  await page.goto("/research/new");
  await expect(page.getByText("Team for this run")).toContainText("Team for this run");
  await expect(page.locator("summary", { hasText: "Team for this run" })).toContainText(
    "1 own Researcher, always a code example, only 1 site",
  );
  await startFromWorkspace(page, uniqueTopic("Limits of vector search"));
  await expectTeamFinished(page, { coder: "completed" });
  await expect(page.getByRole("list", { name: "Run events" })).toContainText("Read “Official documentation”");
  await expect(page.getByRole("list", { name: "Run events" })).not.toContainText("Engineering blog post");
  await page.getByRole("tab", { name: "Methodology" }).click();
  await expect(page.getByRole("tabpanel", { name: "Methodology" })).toContainText("Skeptic: looked for risks and what critics say");
});

test("a run can have a team of its own, and the saved one stays", async ({ page }) => {
  await page.goto("/research/new");
  await page.getByLabel("Research topic").fill(uniqueTopic("One run with another team"));
  await page.getByText("Team for this run").click();
  const team = page.locator("details", { hasText: "Team for this run" });
  await team.getByRole("button", { name: "Add a Researcher" }).click();
  await team.getByLabel("Name").fill("Accountant");
  await team.getByLabel("Looks for").fill("what it costs");

  // The plan can give a question to the own Researcher.
  await page.getByRole("button", { name: "Preview the plan" }).click();
  await page.getByRole("combobox", { name: /^Researcher/ }).first().selectOption("Accountant");
  await page.getByRole("button", { name: "Start research" }).click();
  await expectTeamFinished(page);
  await page.getByRole("tab", { name: /^Evidence/ }).click();
  await expect(page.getByRole("tabpanel", { name: /^Evidence/ })).toContainText("Accountant: 3 findings");

  await page.goto("/team");
  await expect(page.getByRole("form", { name: "Team" }).getByRole("button", { name: "Use the standard team" })).toBeDisabled();
});

test("the standard team comes back with one button", async ({ page }) => {
  await page.goto("/team");
  const form = page.getByRole("form", { name: "Team" });
  await form.getByLabel("Note").first().fill("Ask about costs.");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(form.getByRole("status")).toHaveText("Saved.");
  await page.reload();
  await expect(form.getByLabel("Note").first()).toHaveValue("Ask about costs.");
  await form.getByRole("button", { name: "Use the standard team" }).click();
  await expect(form.getByLabel("Note").first()).toHaveValue("");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(form.getByRole("status")).toHaveText("Saved.");
  await startFromWorkspace(page, uniqueTopic("Back to the standard team"));
  await expectTeamFinished(page);
  await expect(agentCard(page, "Planner")).toContainText("Which index should be used?");
});
