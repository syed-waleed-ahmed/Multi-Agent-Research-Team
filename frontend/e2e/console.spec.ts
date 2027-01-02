import { expect, test } from "@playwright/test";
import { Workspace, trackConsoleErrors, uniqueTopic } from "./helpers";

test("every screen loads without console errors (light and dark)", async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const project = await workspace.project("Console check");
  const [first, second] = [
    await workspace.run(uniqueTopic("Console check"), { project_id: project.id }),
    await workspace.run(uniqueTopic("Console check, again")),
  ];
  const screens: [path: string, heading: string | RegExp][] = [
    ["/", "Research you can check, sentence by sentence"],
    ["/about", "How the research team works"],
    ["/workspace", "Overview"],
    ["/research", "Research"],
    ["/research/new", "New research"],
    [`/research/new?from=${first}`, "New research"],
    [`/research/${first}`, /^Console check/],
    ["/projects", "Projects"],
    [`/projects/${project.id}`, "Console check"],
    ["/sources", "Sources"],
    [`/compare?a=${first}&b=${second}`, "Compare runs"],
    ["/analytics", "Analytics"],
    ["/team", "Team"],
    ["/settings", "Settings"],
    ["/not-a-page", "Page not found"],
  ];
  const errors = trackConsoleErrors(page);
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    for (const [path, heading] of screens) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
      await expect(page.locator('[aria-busy="true"]')).toHaveCount(0);
      expect(errors, `${path} in ${colorScheme} mode`).toEqual([]);
    }
  }
});
