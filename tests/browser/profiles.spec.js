const { test, expect } = require("@playwright/test");

const topic = "Urban heat mitigation";
const sections = [
  "Abstract", "Introduction", "Methodology", "Taxonomy", "Comparative Analysis",
  "Limitations", "Future Directions", "References"
];

async function openRun(page, profile) {
  await page.locator("#new-run-button").click();
  await expect(page.locator("#new-run-profile")).toHaveValue("memory");
  await expect(page.locator("#new-run-corpus")).not.toHaveValue("");
  await page.locator("#new-run-profile").selectOption(profile);
  await page.locator("#new-run-topic").fill(topic);
}

async function preview(page, profile) {
  const response = page.waitForResponse("**/api/plan");
  await page.locator("#preview-plan-button").click();
  const result = await response;
  expect(result.request().postDataJSON()).toEqual({ profile, topic });
  expect(result.status()).toBe(200);
  await expect(page.locator("#plan-preview")).toBeVisible();
  return result.json();
}

test("general discovery starts only with the latest approved plan, without a memory seed", async ({ page }) => {
  const starts = [];
  await page.route("**/api/runs", (route) => {
    if (route.request().method() !== "POST") return route.continue();
    starts.push(route.request().postDataJSON());
    return route.fulfill({ status: 202, json: { job_id: "job_plan", kind: "start", status: "queued" } });
  });
  await page.route("**/api/jobs/job_plan", (route) => route.fulfill({
    json: { job_id: "job_plan", kind: "start", status: "succeeded" }
  }));
  await page.goto("/");
  await openRun(page, "general");
  const start = page.locator("#start-run-button");
  const approved = page.locator("#plan-approved");
  await expect(page.locator("#new-run-corpus")).toHaveValue("");
  await expect(page.locator("#new-run-queries")).toBeHidden();
  await expect(start).toBeDisabled();
  const plan = await preview(page, "general");
  await expect(page.locator("#plan-sections")).toHaveValue(sections.join("\n"));
  await expect(start).toBeDisabled();
  await approved.check();
  await expect(start).toBeEnabled();
  const queries = ['"cool roofs" AND heat', "urban tree cover"];
  await page.locator("#plan-queries").fill(queries.join("\n"));
  await expect(approved).not.toBeChecked();
  await expect(start).toBeDisabled();
  expect(starts).toEqual([]);
  await approved.check();
  await start.click();
  await expect(page.locator("#new-run-dialog")).toBeHidden();
  expect(starts).toHaveLength(1);
  expect(starts[0]).toMatchObject({ topic, discover: true, corpus_path: "", plan_approved: true });
  expect(starts[0].research_plan).toEqual({ ...plan, queries });
  expect(starts[0]).not.toHaveProperty("queries");
  await page.locator("#new-run-button").click();
  await expect(page.locator("#new-run-profile")).toHaveValue("memory");
  await expect(page.locator("#new-run-topic")).toHaveValue("");
  await expect(page.locator("#plan-preview")).toBeHidden();
  await expect(approved).not.toBeChecked();
});

test("mobile custom plan validates the outline and local corpus in Chinese", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  const starts = [];
  await page.route("**/api/runs", (route) => {
    if (route.request().method() !== "POST") return route.continue();
    starts.push(route.request().postDataJSON());
    return route.fulfill({ status: 400, json: { error: { code: "invalid_request" } } });
  });
  await page.goto("/");
  await page.locator("#language-toggle").click();
  await openRun(page, "custom");
  await page.locator("#new-run-discover").uncheck();
  await expect(page.locator("#preview-plan-button")).toHaveText("预览计划");
  const plan = await preview(page, "custom");
  const corpus = page.locator("#new-run-corpus");
  const titles = page.locator("#plan-sections");
  const approval = page.getByRole("checkbox", { name: "我已审核并批准此研究计划。" });
  const start = page.locator("#start-run-button");
  await approval.check();
  await start.click();
  await expect(corpus).toBeFocused();
  await corpus.fill("urban-heat.json");
  for (const title of ["## Methods", "C# Methods", "Methods\nmethods", "题".repeat(121)]) {
    await titles.fill(`Abstract\n${title}\nReferences`);
    await approval.check();
    await start.click();
    await expect(page.locator("#new-run-error")).toContainText("标题");
    await expect(titles).toBeFocused();
    expect(starts).toEqual([]);
  }
  const outline = ["Abstract", "Cooling strategies", "References"];
  await titles.fill(outline.join("\n"));
  await approval.check();
  await start.click();
  await expect(page.locator("#new-run-error")).toContainText("请检查研究计划");
  expect(starts[0]).toMatchObject({ discover: false, corpus_path: "urban-heat.json", plan_approved: true });
  expect(starts[0].research_plan).toEqual({ ...plan, sections: outline });
  await expect(titles).toHaveValue(outline.join("\n"));
  expect(await page.locator("#new-run-dialog").evaluate((dialog) =>
    dialog.scrollWidth <= dialog.clientWidth)).toBe(true);
  await page.locator("#new-run-topic").fill("New topic");
  await expect(page.locator("#plan-preview")).toBeHidden();
  await expect(start).toBeDisabled();
});

test("optional memory preview keeps the fixed outline and can return to direct start", async ({ page }) => {
  await page.goto("/");
  await openRun(page, "memory");
  const seed = await page.locator("#new-run-corpus").inputValue();
  await page.locator("#new-run-queries").fill("agent memory evaluation");
  const plan = await preview(page, "memory");
  await expect(page.locator("#plan-queries")).toHaveValue("agent memory evaluation");
  await expect(page.locator("#plan-sections")).toHaveValue(plan.sections.join("\n"));
  await expect(page.locator("#plan-sections")).not.toBeEditable();
  await expect(page.locator("#start-run-button")).toBeDisabled();
  await page.locator("#discard-plan-button").click();
  await expect(page.locator("#start-run-button")).toBeEnabled();
  await expect(page.locator("#new-run-corpus")).toHaveValue(seed);
  await expect(page.locator("#new-run-queries")).toHaveValue("agent memory evaluation");
});

test("a late plan cannot populate a different profile", async ({ page }) => {
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  await page.route("**/api/plan", async (route) => {
    const response = await route.fetch();
    await gate;
    await route.fulfill({ response });
  });
  await page.goto("/");
  await openRun(page, "general");
  const request = page.waitForRequest("**/api/plan");
  await page.locator("#preview-plan-button").click();
  await request;
  await page.locator("#new-run-profile").selectOption("custom");
  const response = page.waitForResponse("**/api/plan");
  release();
  await (await response).finished();
  await expect(page.locator("#plan-preview")).toBeHidden();
  await expect(page.locator("#new-run-error")).toBeHidden();
  await expect(page.locator("#preview-plan-button")).toBeEnabled();
});

test("saved plan and agent history survive resume but never follow a different run", async ({ page }) => {
  const plan = {
    version: 1, profile: "custom", topic, sections,
    questions: ["How effective are <strong>green roofs</strong>?"],
    keywords: ["green roofs"], queries: ["green roofs AND cooling"],
    inclusion_criteria: ["Field measurements"], exclusion_criteria: ["Indoor studies"],
    rubric: ["Report effect sizes"]
  };
  const run = { run_id: "run_heat", topic, status: "failed", current_stage: "reviewing", corpus_version: 1 };
  const legacy = { ...run, run_id: "run_old", topic: "Legacy run", status: "completed", current_stage: "completed" };
  const job = { job_id: "job_resume", kind: "resume", status: "queued" };
  const timeline = [];
  function record(event_type, agent_id, extra = {}) {
    timeline.push({
      event_type, created_at: new Date(Date.UTC(2026, 0, 1, 12, timeline.length)).toISOString(),
      stage: agent_id === "writer" ? "drafting" : "reviewing",
      payload: { agent_id, iteration: 1, ...extra }
    });
  }
  record("agent_started", "writer");
  record("agent_completed", "writer");
  record("agent_failed", "domain_review", { error_type: "TimeoutError" });
  await page.route("**/api/**", (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    if (pathname === "/api/stream") return route.fulfill({ status: 204 });
    if (pathname === "/api/jobs" || pathname.endsWith("/candidates")) return route.fulfill({ json: [] });
    if (pathname === "/api/runs") return route.fulfill({ json: [run, legacy] });
    if (pathname === "/api/runs/run_heat") {
      return route.fulfill({ json: { run, research_plan: plan, agent_timeline: timeline } });
    }
    if (pathname === "/api/runs/run_old") {
      return route.fulfill({ json: { run: legacy, research_plan: null, agent_timeline: [] } });
    }
    if (pathname === "/api/runs/run_heat/resume" && request.method() === "POST") {
      expect(request.postDataJSON()).toEqual({});
      return route.fulfill({ status: 202, json: job });
    }
    if (pathname === "/api/jobs/job_resume") {
      record("agent_reused", "writer");
      record("agent_completed", "domain_review");
      Object.assign(run, { status: "completed", current_stage: "completed" });
      return route.fulfill({ json: { ...job, status: "succeeded", result: { run_id: run.run_id } } });
    }
    return route.abort();
  });

  await page.goto("/?run=run_heat");
  await page.getByRole("tab", { name: "Research plan" }).click();
  await expect(page.locator("#plan-profile")).toHaveText("Custom");
  const saved = page.locator("#saved-plan-fields");
  await expect(saved).toContainText(plan.questions[0]);
  await expect(saved.locator("strong")).toHaveCount(0);
  await expect(saved).toContainText(plan.rubric[0]);
  await page.locator("#agent-timeline summary").click();
  const history = page.locator("#timeline-events");
  await expect(history).toContainText("Started");
  await expect(history).toContainText("Iteration 1");
  await expect(history).toContainText("TimeoutError");
  await page.locator("#resume-run-button").click();
  await expect(page.locator("#run-status")).toHaveText("Completed");
  await expect(history.locator("li")).toHaveCount(5);
  await expect(history.locator('[data-event="agent_reused"]')).toContainText("Reused on resume");
  await expect(saved).toBeVisible();
  await page.locator("#language-toggle").click();
  await expect(history).toContainText("继续运行时复用了已有结果");
  await expect(saved).toContainText("纳入标准");
  await page.locator(".run-button", { hasText: legacy.topic }).click();
  await expect(page.locator("#run-topic")).toHaveText(legacy.topic);
  await expect(page.locator("#research-plan")).toBeHidden();
  await expect(saved).toBeEmpty();
  await expect(history).toBeEmpty();
  await expect(page.locator("#timeline-latest")).toHaveText("暂无 Agent 活动");
});
