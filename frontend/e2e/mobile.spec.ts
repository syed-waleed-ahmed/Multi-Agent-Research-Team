import { expect, test } from "@playwright/test";
import { Workspace, expectReport, expectTeamFinished, hasHorizontalOverflow, startFromWorkspace, uniqueTopic } from "./helpers";

test.use({ viewport: { width: 360, height: 740 }, isMobile: true, hasTouch: true });

test("landing and navigation work at 360px without horizontal scrolling", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(await hasHorizontalOverflow(page)).toBe(false);

  // Desktop navigation collapses into a menu.
  await expect(page.getByRole("navigation", { name: "Main" })).toBeHidden();
  await page.getByRole("button", { name: "Open menu" }).click();
  const mobileNav = page.getByRole("navigation", { name: "Mobile" });
  await expect(mobileNav).toBeVisible();
  await mobileNav.getByRole("link", { name: "About & docs" }).click();
  await expect(page).toHaveURL(/\/about$/);
  await expect(mobileNav).toBeHidden();
  expect(await hasHorizontalOverflow(page)).toBe(false);
});

test("a full run and its report fit a 360px screen", async ({ page }) => {
  await startFromWorkspace(page, uniqueTopic("Mobile layout check for a long research topic name"));
  expect(await hasHorizontalOverflow(page)).toBe(false);

  await expectReport(page);
  expect(await hasHorizontalOverflow(page)).toBe(false);

  await page.getByRole("tab", { name: /^Evidence/ }).click();
  await expect(page.getByRole("tabpanel", { name: /^Evidence/ })).toContainText("First version");
  expect(await hasHorizontalOverflow(page)).toBe(false);

  await page.getByRole("tab", { name: /^Sources/ }).click();
  await expect(page.getByRole("tabpanel", { name: /^Sources/ })).toContainText("docs.example.org");
  expect(await hasHorizontalOverflow(page)).toBe(false);

  await expectTeamFinished(page);
  expect(await hasHorizontalOverflow(page)).toBe(false);
});

test("the screens of the workspace fit 360px and are reached from the menu", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const project = await workspace.project("A project with a rather long name for a small screen");
  await workspace.run(uniqueTopic("A long topic about retrieval-augmented generation, Postgres and a team of five"), {
    project_id: project.id,
  });
  await workspace.run(uniqueTopic("An outage in between [provider-down]"));

  await page.goto("/workspace");
  await expect(page.getByTestId("run")).toHaveCount(2);
  expect(await hasHorizontalOverflow(page)).toBe(false);
  for (const name of ["Research", "Projects", "Sources", "Analytics", "Team", "Settings"]) {
    await page.getByRole("button", { name: "Open menu" }).click();
    const menu = page.getByRole("dialog", { name: "Menu" });
    await menu.getByRole("link", { name, exact: true }).click();
    await expect(menu).toBeHidden();
    await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
    await expect(page.locator('[aria-busy="true"]')).toHaveCount(0);
    expect(await hasHorizontalOverflow(page), name).toBe(false);
  }
  await page.getByRole("link", { name: "New research" }).click();
  await page.getByLabel("Research topic").fill("Plan on a phone");
  await page.getByRole("button", { name: "Preview the plan" }).click();
  await expect(page.getByLabel("Question 2", { exact: true })).toBeVisible();
  expect(await hasHorizontalOverflow(page)).toBe(false);
});
