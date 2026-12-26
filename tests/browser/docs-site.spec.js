const { test, expect } = require("@playwright/test");

test("renders the public documentation without responsive overflow", async ({ page }) => {
  const widths = [320, 375, 414, 768, 1440];

  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");

    await expect(page.getByRole("heading", {
      name: "Multi-Agent Literature Review System",
      level: 1
    })).toBeVisible();
    await expect(page.getByRole("link", { name: "Start locally" })).toBeVisible();

    const image = page.locator(".lr-workbench-shot img");
    await expect(image).toBeVisible();
    expect(await image.evaluate((element) => element.naturalWidth)).toBeGreaterThan(1000);

    const dimensions = await page.evaluate(() => ({
      clientWidth: document.documentElement.clientWidth,
      scrollWidth: document.documentElement.scrollWidth
    }));
    expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.clientWidth);
  }
});

test("v0.9.3 workspace guide renders the actual reader", async ({ page }) => {
  await page.goto("/releases/v0.9.3/");
  await expect(page.locator("article h1")).toContainText("v0.9.3");
  await page.goto("/evidence-workspace/");
  await expect(page.locator("article")).toContainText("Tesseract");
  const shot = page.locator("article img[src*='evidence-workspace.png']").first();
  await expect(shot).toBeVisible();
  await expect.poll(() => shot.evaluate((el) => el.naturalWidth)).toBeGreaterThan(700);
});

test("v0.9.2 links to scoped claim verification and the new decisions", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".lr-release")).toContainText("v0.9.3");
  await page.goto("/releases/v0.9.2/");
  await page.getByRole("link", { name: "claim verification guide", exact: true }).click();
  await expect(page).toHaveURL(/\/claim-verification\/$/);
  for (const term of ["hybrid_adjudication", "request_search", "acknowledge_conflict"]) {
    await expect(page.locator("article")).toContainText(term);
  }
});

test("v0.9.1 links to the supplemental research guide", async ({ page }) => {
  await page.goto("/releases/v0.9.1/");
  await expect(page.locator("article h1")).toContainText("v0.9.1");
  await page.locator("article a[href*='supplemental-discovery']").first().click();
  await expect(page).toHaveURL(/\/supplemental-discovery\/$/);
  await expect(page.locator("article h1")).toContainText("Supplemental discovery");
  await expect(page.locator("article")).toContainText("research-decide");
});

test("keeps the Chinese quick start reachable from navigation", async ({ page }) => {
  await page.goto("/zh/quick-start/");

  await expect(page.getByRole("heading", { name: "中文快速开始", level: 1 })).toBeVisible();
  await expect(page.getByText("该项目是本地优先的文献综述工作流。", { exact: false })).toBeVisible();
});
