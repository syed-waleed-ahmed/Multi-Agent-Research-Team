import { expect, test, type Page } from "@playwright/test";
import { JOB_URL, agentCard, expectReport, jobStatus, startFromWorkspace, uniqueTopic } from "./helpers";

const timelineOf = (page: Page) => page.getByRole("list", { name: "Run events" });

test("a provider outage ends the run with a clear error", async ({ page }) => {
  await startFromWorkspace(page, uniqueTopic("Edge caching strategies [provider-down]"));

  await expect(jobStatus(page)).toHaveText("Failed");
  const alert = page.getByRole("alert").filter({ hasText: "AI provider unavailable" });
  await expect(alert).toBeVisible();
  await expect(alert).toContainText("The AI provider is temporarily unavailable");
  await expect(agentCard(page, "Planner")).toHaveAttribute("data-status", "failed");
  await expect(agentCard(page, "Researcher")).toHaveAttribute("data-status", "pending");
  await expect(timelineOf(page)).toContainText("Run failed");
  // The run can go on from here or start again.
  await expect(alert.getByRole("button", { name: "Start again" })).toBeEnabled();
  await alert.getByRole("button", { name: "Continue this run" }).click();
  await expect(timelineOf(page)).toContainText("The run goes on where it stopped");
  await expect(jobStatus(page)).toHaveText("Failed");
});

test("a run that stopped is continued on its page and ends with a report", async ({ page }) => {
  await startFromWorkspace(page, uniqueTopic("Managed databases [stops-once]"));
  await expect(jobStatus(page)).toHaveText("Failed");
  await expect(agentCard(page, "Researcher")).toHaveAttribute("data-status", "completed");
  await expect(agentCard(page, "Writer")).toHaveAttribute("data-status", "failed");
  const address = page.url();
  await page.getByRole("button", { name: "Continue this run" }).click();
  await expectReport(page);
  expect(page.url()).toBe(address);
  await expect(page.getByTestId("check-summary")).toContainText("7 of 7 statements");
});

test("a failed run is started again with the same settings", async ({ page }) => {
  await startFromWorkspace(page, uniqueTopic("Once more [provider-down]"));
  await expect(jobStatus(page)).toHaveText("Failed");
  const first = page.url();
  await page.getByRole("button", { name: "Start again" }).click();
  await expect(page).not.toHaveURL(first);
  await expect(page).toHaveURL(JOB_URL);
  await expect(page.getByRole("heading", { level: 1, name: /^Once more/ })).toBeVisible();
});

test("a provider rate limit shows the retry and a clear rate-limit message", async ({ page }) => {
  await startFromWorkspace(page, uniqueTopic("Kubernetes autoscaling [rate-limit]"));

  await expect(jobStatus(page)).toHaveText("Failed");
  const alert = page.getByRole("alert").filter({ hasText: "AI provider rate limit reached" });
  await expect(alert).toBeVisible();
  await expect(alert).toContainText("free-tier rate limit was reached");
  await expect(alert).toContainText("apply per minute and per day");

  const timeline = timelineOf(page);
  await expect(timeline).toContainText(/Provider rate limited; retrying in \ds/);
  await expect(timeline).toContainText(/Rate limited by the provider, waiting [\d.]+s/);
});

test("cancelling an active run stops it", async ({ page }) => {
  await startFromWorkspace(page, uniqueTopic("Long-running analysis of message queues [slow]"));

  await expect(agentCard(page, "Planner")).toHaveAttribute("data-status", "running");
  await expect(page.getByText("Live", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Cancel run" }).click();

  await expect(jobStatus(page)).toHaveText("Cancelled");
  await expect(agentCard(page, "Planner")).toHaveAttribute("data-status", "cancelled");
  await expect(agentCard(page, "Fact-checker")).toHaveAttribute("data-status", "pending");
  await expect(page.getByRole("alert").filter({ hasText: "This run was cancelled" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Cancel run|Cancelling/ })).toHaveCount(0);

  const timeline = timelineOf(page);
  await expect(timeline).toContainText("Run cancelled");
  await expect(timeline).not.toContainText("Run failed");
});

test("the cancel button is only offered to the browser that started the run", async ({ page, browser }) => {
  await startFromWorkspace(page, uniqueTopic("Observability for serverless apps [slow]"));
  await expect(page.getByRole("button", { name: "Cancel run" })).toBeVisible();

  const other = await browser.newContext();
  const visitor = await other.newPage();
  await visitor.goto(page.url());
  await expect(visitor.getByTestId("job-status")).toHaveText(/Queued|Running/);
  await expect(visitor.getByRole("button", { name: "Cancel run" })).toHaveCount(0);
  await other.close();

  await page.getByRole("button", { name: "Cancel run" }).click();
  await expect(jobStatus(page)).toHaveText("Cancelled");
});

test("an exhausted daily quota shows the friendly limit message", async ({ page }) => {
  await page.route("**/api/v1/research", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    await route.fulfill({
      status: 429,
      contentType: "application/json",
      headers: { "Retry-After": "86400" },
      body: JSON.stringify({
        error: {
          code: "daily_limit",
          message:
            "You have reached the daily limit of 10 research runs. This keeps the free service available for everyone.",
          request_id: "e2e-request-0001",
          retry_after_seconds: 86400,
        },
      }),
    });
  });

  await page.goto("/research/new");
  await page.getByLabel("Research topic").fill("Quota check topic");
  await page.getByRole("button", { name: "Start research" }).click();

  const alert = page.getByRole("alert").filter({ hasText: "Daily limit reached" });
  await expect(alert).toBeVisible();
  await expect(alert).toContainText("You have reached the daily limit of 10 research runs.");
  await expect(alert).toContainText("Try again in about 24 hours.");
  await expect(page).toHaveURL(/\/research\/new$/);
  await expect(page.getByLabel("Research topic")).toHaveValue("Quota check topic");
  await expect(page.getByRole("button", { name: "Start research" })).toBeEnabled();
});

test("form validation explains a too-short topic without calling the API", async ({ page }) => {
  let posted = false;
  await page.route("**/api/v1/research", async (route) => {
    if (route.request().method() === "POST") posted = true;
    await route.fallback();
  });
  await page.goto("/research/new");
  await page.getByLabel("Research topic").fill("ab");
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByText("Enter at least 3 characters.")).toBeVisible();
  await expect(page.getByLabel("Research topic")).toHaveAttribute("aria-invalid", "true");
  expect(posted).toBe(false);
});

test("a link to a run that is gone is explained", async ({ page }) => {
  await page.goto("/research/0123456789abcdef0123456789abcdef");
  await expect(page.getByRole("heading", { name: "This research is no longer available" })).toBeVisible();
  await page.getByRole("link", { name: "Your research" }).click();
  await expect(page).toHaveURL(/\/research$/);
});

test("the app keeps working when localStorage is blocked", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      get() {
        throw new DOMException("The operation is insecure.", "SecurityError");
      },
    });
  });
  await startFromWorkspace(page, uniqueTopic("Blocked storage check"));
  await expectReport(page);
  // The key lasts as long as the tab, and the settings say so.
  const navigation = page.getByRole("navigation", { name: "Workspace" });
  await navigation.getByRole("link", { name: "Research" }).click();
  await expect(page.getByTestId("run")).toContainText("Blocked storage check");
  await navigation.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByText("This browser does not store data for the site")).toBeVisible();
});

test("unknown pages show a helpful 404", async ({ page }) => {
  await page.goto("/this-page-does-not-exist");
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
  await page.getByRole("link", { name: "Your workspace" }).click();
  await expect(page).toHaveURL(/\/workspace$/);
});

test("a list that cannot be loaded offers another try", async ({ page }) => {
  let refused = true;
  await page.route(/\/api\/v1\/research\?/, async (route) => {
    if (!refused) return route.fallback();
    await route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({
        error: { code: "internal_error", message: "An unexpected error occurred.", request_id: "e2e-0002", retry_after_seconds: null },
      }),
    });
  });
  await page.goto("/research");
  await expect(page.getByRole("alert")).toBeVisible();
  refused = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Nothing researched yet")).toBeVisible();
});
