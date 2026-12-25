const { test, expect } = require("@playwright/test");

test("creates a local run, streams completion, and preserves selection", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "Literature Review Workbench" })).toBeVisible();
  await expect(page.locator("#stream-state")).toHaveText("Connected");
  const previous = await page.locator(".run-button.selected").first().getAttribute("href", { timeout: 500 })
    .catch(() => null);
  await page.locator("#new-run-button").click();
  await page.locator("#new-run-topic").fill("Browser recovery test");
  await page.locator("#new-run-discover").uncheck();
  await page.locator("#start-run-button").click();

  await expect(page.getByRole("dialog", { name: "New discovery run" })).not.toBeVisible();
  if (previous) {
    const created = page.locator(".run-button", { hasText: "Browser recovery test" }).first();
    await expect(created).toBeVisible();
    await expect(page.locator(".run-button.selected")).toHaveAttribute("href", previous);
    await created.click();
  }
  await expect(page.locator("#run-topic")).toHaveText("Browser recovery test");
  await expect(page.locator("#run-status")).toHaveText("Completed", { timeout: 15_000 });
  const selectedHref = await page.locator(".run-button.selected").getAttribute("href");
  expect(selectedHref).toContain("?run=run_");

  await page.reload();
  await expect(page.locator("#run-topic")).toHaveText("Browser recovery test");
  await expect(page.locator("#run-status")).toHaveText("Completed");
  await expect(page.locator("#stream-state")).toHaveText("Connected");
});

for (const [kind, submitPath, failedRefresh] of [
  ["resume", "/api/runs/run_a/resume"],
  ["resume", "/api/runs/run_a/resume", "/api/runs/run_b/candidates"],
  ["resume", "/api/runs/run_a/resume", "/api/runs/run_b"],
  ["discovery_retry", "/api/runs/run_a/retry-discovery"],
  ["start", "/api/runs"]
]) {
  test(`${kind} completion preserves selection and draft after ${failedRefresh || 'refresh'}`, async ({ page }) => {
    const runA = {
      run_id: "run_a", topic: "Run A", status: "waiting", current_stage: "awaiting_corpus_approval"
    };
    const runB = { ...runA, run_id: "run_b", topic: "Run B", candidate_counts: { pending: 1 } };
    const runC = { ...runA, run_id: "run_c", topic: "Run C" };
    const job = { job_id: "job_1", kind, status: "queued" };
    let finishJob;
    const completion = new Promise((resolve) => { finishJob = resolve; });
    let completed = false;
    let failed = false;

    await page.route("**/api/**", async (route) => {
      const request = route.request();
      const { pathname } = new URL(request.url());
      if (request.method() === "POST") {
        expect(pathname).toBe(submitPath);
        return route.fulfill({ status: 202, json: job });
      }
      if (pathname === "/api/stream") return route.fulfill({ status: 204 });
      if (pathname === "/api/jobs") return route.fulfill({ json: [] });
      if (pathname === "/api/jobs/job_1") {
        await completion;
        completed = true;
        const result = { run_id: kind === "start" ? runC.run_id : runA.run_id };
        return route.fulfill({ json: { ...job, status: "succeeded", result } });
      }
      const runs = completed && kind === "start" ? [runC, runA, runB] : [runA, runB];
      if (pathname === "/api/runs") return route.fulfill({ json: runs });
      if (completed && pathname === failedRefresh && !failed) {
        failed = true;
        return route.fulfill({ status: 503, json: { error: { code: "network_error" } } });
      }
      const run = runs.find((item) => pathname === `/api/runs/${item.run_id}`);
      if (run) {
        return route.fulfill({ json: {
          run, candidate_counts: run.candidate_counts, discovery_summary: { enabled: true, issue: "ok" }
        } });
      }
      if (pathname === "/api/runs/run_b/candidates") {
        return route.fulfill({ json: [{
          candidate_id: "paper_b", status: "pending", title: completed ? "Paper B refreshed" : "Paper B"
        }] });
      }
      if (pathname.endsWith("/candidates")) return route.fulfill({ json: [] });
      return route.abort();
    });

    await page.goto("/?run=run_a");
    await expect(page.locator("#resume-run-button")).toBeEnabled();
    const submitted = page.waitForResponse((response) =>
      response.request().method() === "POST" && new URL(response.url()).pathname === submitPath
    );
    if (kind === "resume") {
      await page.locator("#resume-run-button").click();
    } else if (kind === "discovery_retry") {
      await page.locator("#retry-discovery-button").click();
      await page.locator('input[name="retry-providers"]').first().check();
      await page.locator('#retry-discovery-form button[type="submit"]').click();
    } else {
      await page.locator("#new-run-button").click();
      await page.locator("#new-run-topic").fill(runC.topic);
      await page.locator("#new-run-discover").uncheck();
      await page.locator("#start-run-button").click();
    }

    expect((await submitted).status()).toBe(202);
    await page.locator(".run-button", { hasText: runB.topic }).click();
    await page.locator("#candidates-body .candidate-row", { hasText: "Paper B" }).click();
    const draft = { category: "Methods", contribution: "New approach", tags: "review, test", reason: "Relevant" };
    for (const [field, value] of Object.entries(draft)) {
      await page.locator(`#candidate-${field}`).fill(value);
    }
    finishJob();
    if (failedRefresh) {
      await expect(page.locator("#feedback")).toHaveText("The server could not be reached.");
      await expect(page.locator("#candidate-reason")).toHaveValue(draft.reason);
      await expect(page.locator("#approve-button")).toBeDisabled();
    } else {
      await expect(page.locator("#feedback")).toHaveText("Job completed.");
    }
    await expect(page.locator("#candidate-title")).toHaveText("Paper B refreshed");
    await expect(page.locator("#approve-button")).toBeEnabled();
    await expect(page.locator(".run-button.selected")).toContainText(runB.topic);
    await expect(page.locator("#run-topic")).toHaveText(runB.topic);
    await expect(page).toHaveURL(/\?run=run_b$/);
    expect(await page.evaluate(() => localStorage.getItem("literature-review-selected-run-id"))).toBe("run_b");
    for (const [field, value] of Object.entries(draft)) {
      await expect(page.locator(`#candidate-${field}`)).toHaveValue(value);
    }
  });
}

test("real General plan reaches the three-report synthesis and survey preview", async ({ page }) => {
  await page.goto("/");
  await page.locator("#new-run-button").click();
  await page.locator("#new-run-profile").selectOption("general");
  await page.locator("#new-run-topic").fill("Urban heat mitigation");
  await page.locator("#new-run-discover").uncheck();
  await page.locator("#new-run-corpus").fill("tests/fixtures/urban_heat.json");
  await page.locator("#preview-plan-button").click();
  await page.locator("#plan-approved").check();
  await page.locator("#start-run-button").click();
  await expect(page.locator("#new-run-dialog")).not.toBeVisible();
  await page.locator(".run-button", { hasText: "Urban heat mitigation" }).first().click();
  await expect(page.locator("#run-status")).toHaveText("Completed", { timeout: 15000 });
  await page.reload();
  await page.locator("#agent-timeline summary").click();
  const synthesis = page.locator('#timeline-events [data-event="agent_completed"]')
    .filter({ hasText: "Review Synthesizer" });
  for (const label of ["Citation audit", "Domain review", "Structure review"]) {
    await expect(synthesis).toContainText(label);
  }
  await page.locator("#preview-run-button").click();
  await expect(page.locator("#survey-preview")).toContainText("[fixture_heat]");
  await expect(page.locator("#survey-preview")).not.toContainText("Agent Memory");
});

test("persists the bilingual interface preference", async ({ page }) => {
  await page.goto("/");
  await page.locator("#language-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
  await expect(page.locator("#runs-heading")).toHaveText("研究任务");

  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
  await expect(page.locator("#stream-state")).toHaveText("已连接");
});
