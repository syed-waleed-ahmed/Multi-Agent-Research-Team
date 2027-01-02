import { expect, test } from "@playwright/test";
import { Workspace, expectReport, uniqueTopic } from "./helpers";

test.beforeEach(async ({ page, context, request }) => {
  const workspace = new Workspace(request);
  await workspace.openIn(context);
  const id = await workspace.run(uniqueTopic("Evidence beside the report"));
  await page.goto(`/research/${id}`);
  await expectReport(page);
});

test.describe("on a wide screen", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("a number in the report opens its evidence beside the text, with the mouse", async ({ page }) => {
    const report = page.getByRole("article", { name: "Report" });
    const number = report
      .getByRole("listitem")
      .filter({ hasText: "has a default of 40" })
      .getByRole("button", { name: "Evidence from source 1" });
    await expect(number).toHaveAttribute("title", /The setting ef_search has a default of 40\./);
    await number.click();

    const inspector = page.getByTestId("evidence-inspector");
    await expect(number).toHaveAttribute("aria-expanded", "true");
    await expect(inspector).toContainText("Corrected, then confirmed");
    await expect(inspector).toContainText("First version: “ef_search has a default of 400");
    const page1 = inspector.getByRole("link", { name: /Official documentation/ });
    await expect(page1).toHaveAttribute("href", /^https:\/\/docs\.example\.org\/guide#:~:text=/);
    await expect(page1).toHaveAttribute("rel", "noopener noreferrer nofollow");
    await expect(page1).toHaveAttribute("target", "_blank");
    // The sources of the report make room for the evidence.
    await expect(page.getByRole("complementary", { name: "Cited sources" })).toHaveCount(0);

    // Another number replaces what is shown.
    await report.getByRole("button", { name: "Evidence from source 2" }).first().click();
    await expect(number).toHaveAttribute("aria-expanded", "false");
    await expect(inspector).toContainText("IVFFlat indexes build faster than HNSW indexes");
    await expect(inspector).toContainText("Found for the question");
    await expect(inspector).toContainText("Which index should be used?");

    await inspector.getByRole("button", { name: "Close" }).click();
    await expect(inspector).toHaveCount(0);
    await expect(page.getByRole("complementary", { name: "Cited sources" })).toBeVisible();
  });

  test("the keyboard opens the evidence, and the focus returns to the number", async ({ page }) => {
    const number = page.getByRole("article", { name: "Report" }).getByRole("button", { name: "Evidence from source 1" }).first();
    await number.focus();
    await page.keyboard.press("Enter");
    const inspector = page.getByTestId("evidence-inspector");
    await expect(inspector.getByRole("heading", { name: "Evidence" })).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(inspector.getByRole("button", { name: "Close" })).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(inspector).toHaveCount(0);
    await expect(number).toBeFocused();
    await expect(number).toHaveAttribute("aria-expanded", "false");
  });

  test("leads on to all statements", async ({ page }) => {
    await page.getByRole("button", { name: "Evidence from source 1" }).first().click();
    await page.getByTestId("evidence-inspector").getByRole("button", { name: "All statements" }).click();
    await expect(page.getByRole("tab", { name: "Evidence (8)" })).toBeFocused();
    await expect(page.getByRole("tabpanel", { name: /^Evidence/ })).toBeVisible();
    // Back in the report, nothing is open any more.
    await page.getByRole("tab", { name: "Report" }).click();
    await expect(page.getByTestId("evidence-inspector")).toHaveCount(0);
  });
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 360, height: 740 }, isMobile: true, hasTouch: true });

  test("the evidence opens as a sheet, and the focus returns to the number", async ({ page }) => {
    const number = page.getByRole("button", { name: "Evidence from source 1" }).first();
    await number.tap();
    const sheet = page.getByRole("dialog", { name: "Evidence" });
    await expect(sheet).toContainText("A vector database stores embeddings");
    await page.keyboard.press("Escape");
    await expect(sheet).toBeHidden();
    await expect(number).toBeFocused();
  });

  test("the sheet closes before it leads on to all statements", async ({ page }) => {
    await page.getByRole("button", { name: "Evidence from source 1" }).first().tap();
    const sheet = page.getByRole("dialog", { name: "Evidence" });
    await sheet.getByRole("button", { name: "All statements" }).tap();
    await expect(sheet).toBeHidden();
    const tab = page.getByRole("tab", { name: "Evidence (8)" });
    await expect(tab).toBeFocused();
    await expect(tab).toBeInViewport();
    // The page behind the sheet can be used again.
    await page.getByRole("tab", { name: /^Sources/ }).tap();
    await expect(page.getByRole("tabpanel", { name: /^Sources/ })).toBeVisible();
  });
});
