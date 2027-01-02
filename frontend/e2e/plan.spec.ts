import { expect, test, type Page } from "@playwright/test";
import { JOB_URL, agentCard, expectTeamFinished, uniqueTopic } from "./helpers";

const question = (page: Page, number: number) => page.getByLabel(`Question ${number}`, { exact: true });

test("the plan can be read and changed before the run starts, and the run works on it", async ({ page }) => {
  const topic = uniqueTopic("Which vector index for a small team");
  await page.goto("/research/new");
  await page.getByLabel("Research topic").fill(topic);
  await page.getByRole("button", { name: "Preview the plan" }).click();

  // The questions of the Planner, each with its search.
  await expect(question(page, 1)).toHaveValue("How does a vector database find similar passages?");
  await expect(page.getByLabel("Web search").first()).toHaveValue("overview");
  await expect(question(page, 2)).toHaveValue("Which index should be used?");
  // A preview is not a run.
  await expect(page).toHaveURL(/\/research\/new$/);

  await question(page, 1).fill("What does pgvector need on a small server?");
  await page.getByLabel("Web search").first().fill("pgvector small server");
  await page.getByRole("button", { name: "Remove question 2" }).click();
  await expect(question(page, 2)).toHaveCount(0);
  // The last question stays, as a run needs one.
  await expect(page.getByRole("button", { name: "Remove question 1" })).toBeDisabled();
  await page.getByRole("button", { name: "Add a question" }).click();
  await question(page, 2).fill("When is an index not worth it?");
  await page.getByLabel("Add a code example").check();
  await page.getByRole("button", { name: "Start research" }).click();

  await expect(page).toHaveURL(JOB_URL);
  await expectTeamFinished(page, { coder: "completed" });
  await expect(
    agentCard(page, "Planner").getByRole("list", { name: "Research questions" }).getByRole("listitem"),
  ).toHaveText(["What does pgvector need on a small server?", "When is an index not worth it?"]);
  const timeline = page.getByRole("list", { name: "Run events" });
  await expect(timeline).toContainText("Searched “pgvector small server”");
  // Without a search of its own, a question is searched as it stands.
  await expect(timeline).toContainText("Searched “When is an index not worth it?”");
});

test("an unfinished question is shown before anything starts", async ({ page }) => {
  await page.goto("/research/new");
  await page.getByLabel("Research topic").fill(uniqueTopic("Unfinished plan"));
  await page.getByRole("button", { name: "Preview the plan" }).click();
  await expect(question(page, 2)).toBeVisible();
  await page.getByRole("button", { name: "Add a question" }).click();
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByText("Write the question, or remove it.")).toBeVisible();
  await expect(question(page, 3)).toBeFocused();
  await expect(page).toHaveURL(/\/research\/new$/);

  // At the quick depth two questions are the most.
  await page.getByRole("radio", { name: /^Quick/ }).check({ force: true });
  await expect(page.getByText("This depth works on at most 2 questions. Remove 1, or choose a deeper run.")).toBeVisible();
  await page.getByRole("button", { name: "Remove question 3" }).click();
  await expect(page.getByText(/This depth works on at most/)).toHaveCount(0);
});

test("a plan for another topic says so, and can be given back to the Planner", async ({ page }) => {
  await page.goto("/research/new");
  await page.getByLabel("Research topic").fill("Vector databases");
  await page.getByRole("button", { name: "Preview the plan" }).click();
  await expect(question(page, 1)).toBeVisible();
  await page.getByLabel("Research topic").fill("Message queues");
  await expect(page.getByText("The topic has changed since this plan was made.")).toBeVisible();
  await page.getByRole("button", { name: "Plan again" }).click();
  await expect(page.getByText("The topic has changed since this plan was made.")).toHaveCount(0);
  await page.getByRole("button", { name: "Leave it to the Planner" }).click();
  await expect(question(page, 1)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Preview the plan" })).toBeVisible();
});

test("a provider outage during a preview is explained, and the form stays", async ({ page }) => {
  await page.goto("/research/new");
  await page.getByLabel("Research topic").fill("Edge caching [provider-down]");
  await page.getByRole("button", { name: "Preview the plan" }).click();
  await expect(page.getByRole("alert")).toContainText("The Planner gave no plan");
  await expect(page.getByLabel("Research topic")).toHaveValue("Edge caching [provider-down]");
  await expect(page.getByRole("button", { name: "Preview the plan" })).toBeEnabled();
});

test("what is written in the form is still there after a reload", async ({ page }) => {
  await page.goto("/research/new");
  await page.getByLabel("Research topic").fill("A topic that takes a while to write");
  await page.getByRole("button", { name: "Preview the plan" }).click();
  await question(page, 1).fill("A question of my own");
  await page.reload();
  await expect(page.getByLabel("Research topic")).toHaveValue("A topic that takes a while to write");
  await expect(question(page, 1)).toHaveValue("A question of my own");
});
