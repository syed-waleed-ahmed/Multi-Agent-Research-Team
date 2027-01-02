import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { Workspace, agentCard, expectReport, uniqueTopic } from "./helpers";

const RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];

/** What the rules object to on the screen as it is now, one line for each element. */
async function violations(page: Page): Promise<string[]> {
  const { violations: found } = await new AxeBuilder({ page }).withTags(RULES).analyze();
  return found.flatMap(({ id, nodes }) => nodes.map((node) => `${id}: ${node.target.join(" ")}`));
}

const settled = (page: Page) => expect(page.locator('[aria-busy="true"]')).toHaveCount(0);

/** Shown in two widths, as the layout and what can be scrolled differ. */
const WIDTHS = [1440, 360];

for (const colorScheme of ["light", "dark"] as const) {
  test.describe(`in the ${colorScheme} theme`, () => {
    test.use({ colorScheme, contextOptions: { reducedMotion: "reduce" } });

    test("an empty workspace and the public pages", async ({ page }) => {
      test.slow();
      for (const width of WIDTHS) {
        await page.setViewportSize({ width, height: 800 });
        for (const path of [
          "/", "/about", "/not-a-page", "/workspace", "/research", "/research/new", "/projects", "/sources",
          "/compare", "/analytics", "/team", "/settings", `/research/${"0".repeat(32)}`, `/projects/${"0".repeat(32)}`,
        ]) {
          await page.goto(path);
          await expect(page.locator("main")).not.toBeEmpty();
          await settled(page);
          expect.soft(await violations(page), `${path} at ${width}px`).toEqual([]);
        }
      }
    });

    test("a full workspace", async ({ page, context, request }) => {
      test.slow();
      const workspace = new Workspace(request);
      await workspace.openIn(context);
      const project = await workspace.project("Databases", { objective: "Choose an index.", instructions: "Be brief." });
      const first = await workspace.run(uniqueTopic("Indexes [code]"), { project_id: project.id });
      const second = await workspace.run(uniqueTopic("Indexes again [no-verdict]"), { depth: "standard" });
      const failed = await workspace.run(uniqueTopic("Outage [stops-once]"));
      for (const width of WIDTHS) {
        await page.setViewportSize({ width, height: 800 });
        const check = async (name: string) => expect.soft(await violations(page), `${name} at ${width}px`).toEqual([]);
        for (const path of [
          "/workspace", "/projects", `/projects/${project.id}`, `/compare?a=${first}&b=${second}`, "/analytics", "/settings",
          `/research/${failed}`, `/research/new?project=${project.id}`, `/research/new?continue=${first}`,
        ]) {
          await page.goto(path);
          await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
          await settled(page);
          await check(path);
        }

        await page.goto("/research");
        await page.getByRole("checkbox").first().check();
        await check("selected runs");
        await page.getByRole("button", { name: "Delete" }).click();
        await check("the question before deleting");

        await page.goto("/sources");
        await page.locator("main details summary").first().click();
        await check("the sources with one opened");

        // Every tab of a report.
        await page.goto(`/research/${second}`);
        await expectReport(page);
        for (const tab of await page.getByRole("tab").all()) {
          await tab.click();
          await check(`the tab ${await tab.textContent()}`);
        }
        await page.getByRole("tab", { name: "Report" }).click();
        await page.getByRole("button", { name: "Evidence from source 2" }).first().click();
        await expect(page.getByRole("heading", { name: "Evidence", exact: true })).toBeVisible();
        await check("the evidence of a statement");
        await page.goto(`/research/${first}`);
        await expectReport(page);
        await check("a report with code");
      }
    });

    test("a run at work, the plan and the dialogs", async ({ page }) => {
      test.slow();
      for (const width of WIDTHS) {
        await page.setViewportSize({ width, height: 800 });
        const check = async (name: string) => expect.soft(await violations(page), `${name} at ${width}px`).toEqual([]);

        await page.goto("/research/new");
        await page.getByRole("button", { name: "Start research" }).click();
        await check("the form with an error");
        await page.getByLabel("Research topic").fill(uniqueTopic("Under way [slow]"));
        await page.getByText("Team for this run").click();
        await page.getByRole("button", { name: "Add a Researcher" }).click();
        await page.getByLabel("Name").fill("Skeptic");
        await page.getByLabel("Looks for").fill("risks");
        await page.getByRole("button", { name: "Preview the plan" }).click();
        await expect(page.getByLabel("Question 1", { exact: true })).toBeVisible();
        await check("the plan with an own Researcher");
        await page.getByRole("button", { name: "Start research" }).click();
        await expect(agentCard(page, "Planner")).toHaveAttribute("data-status", /running|completed/);
        await check("a run at work");
        await page.getByRole("button", { name: "Cancel run" }).click();
        await expect(page.getByTestId("job-status")).toHaveText("Cancelled");
        await check("a cancelled run");

        await page.goto("/projects");
        await page.getByRole("button", { name: "New project" }).click();
        await page.getByRole("button", { name: "Create project" }).click();
        await check("the form for a project");
        await page.goto("/settings");
        await page.getByRole("button", { name: "Open another workspace" }).click();
        await check("opening a workspace");
        if (width < 1024) {
          await page.goto("/workspace");
          await page.getByRole("button", { name: "Open menu" }).click();
          await check("the menu");
        }
      }
    });
  });
}
