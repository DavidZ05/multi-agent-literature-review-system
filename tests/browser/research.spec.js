const { test, expect } = require("@playwright/test");

const budget = {
  mode: "manual", max_rounds: 2, max_queries: 3, max_results: 10,
  max_revisions: 2, timeout_minutes: 30, max_cost_usd: null
};
const proposal = {
  round: 1, plan_id: "plan_one", queries: ["<b>urban heat</b> AND tree cover"],
  gaps: [{ kind: "evidence", area: "Longitudinal data" }]
};

async function mockRun(page) {
  const run = {
    run_id: "run_heat", topic: "Urban heat", status: "waiting",
    current_stage: "awaiting_research_approval", corpus_version: 1
  };
  const legacy = { ...run, run_id: "run_old", topic: "Legacy", status: "completed", current_stage: "completed" };
  const usage = {
    calls: 4, retries: 2, failures: 1, reused: 0, input_tokens: 123, output_tokens: null, cost_usd: null
  };
  const progress = {
    budget, pending_plan: proposal, stop_reason: null, gaps: proposal.gaps,
    rounds: [{ ...proposal, status: "pending", added_candidates: 0, added_papers: 0, resolved_gaps: [] }],
    usage: { ...usage, active_ms: 12500, waiting_ms: 0, agents: [{ ...usage, agent_id: "writer", duration_ms: 500 }] }
  };
  const detail = {
    run, research_progress: progress, discovery_summary: { enabled: true, issue: "ok" },
    candidate_counts: { pending: 1 }, agent_timeline: []
  };
  const posts = [];
  const mock = { run, detail, progress, posts, runs: [run, legacy], decisionError: false, failDetail: false };
  await page.addInitScript(() => {
    window.EventSource = class extends EventTarget {
      constructor() {
        super();
        window.notifyRun = () => this.dispatchEvent(new MessageEvent("change", { data: "{}" }));
      }
      close() {}
    };
  });
  await page.route("**/api/**", (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    const path = "/api/runs/run_heat";
    if (request.method() === "POST") {
      posts.push({ pathname, body: request.postDataJSON() });
      if (pathname === path + "/research-decision") {
        if (mock.decisionError) {
          return route.fulfill({ status: 409, json: { error: { code: "invalid_request" } } });
        }
        const { action } = request.postDataJSON();
        progress.pending_plan = null;
        progress.rounds[0].status = action === "approve" ? "approved" : "declined";
        if (mock.dropDecisionResponse) return route.abort("connectionreset");
        return route.fulfill({ json: { research_progress: progress } });
      }
      if (pathname === path + "/resume") {
        return route.fulfill({ status: 202, json: { job_id: "job_one", kind: "resume", status: "queued" } });
      }
      // Keep the dialog open so validation and request recovery can be tested together.
      return route.fulfill({ status: 400, json: { error: { code: "invalid_request" } } });
    }
    if (pathname === "/api/jobs") return route.fulfill({ json: [] });
    if (pathname === "/api/jobs/job_one") return route.fulfill({ json: { status: "succeeded" } });
    if (pathname === "/api/runs") return route.fulfill({ json: mock.runs });
    if (pathname === "/api/runs/run_old") return route.fulfill({ json: { run: legacy } });
    if (pathname === path && mock.failDetail) {
      return route.fulfill({ status: 503, json: { error: { code: "network_error" } } });
    }
    if (pathname === path) return route.fulfill({ json: detail });
    if (pathname === path + "/candidates") {
      return route.fulfill({ json: [{ candidate_id: "paper", title: "Heat study", status: "pending" }] });
    }
    if (pathname.endsWith("/candidates")) return route.fulfill({ json: [] });
    return route.abort();
  });
  return mock;
}

async function refresh(page) {
  await page.waitForFunction(() => Boolean(window.notifyRun));
  const response = page.waitForResponse("**/api/runs/run_heat");
  await page.evaluate(() => window.notifyRun());
  await response;
}

test("real supplemental search requires both approvals and uses the new source", async ({ page }) => {
  await page.goto("/");
  await page.locator("#new-run-button").click();
  await page.locator("#new-run-profile").selectOption("general");
  await page.locator("#new-run-topic").fill("Urban heat");
  await page.locator("#new-run-corpus").fill("tests/fixtures/urban_heat.json");
  await page.locator("#new-run-research-mode").selectOption("manual");
  await page.locator("#research-max-rounds").fill("1");
  await page.locator("#preview-plan-button").click();
  await page.locator("#plan-queries").fill("Urban heat");
  await page.locator("#plan-keywords").fill("albedo");
  await page.locator("#plan-approved").check();
  const started = page.waitForResponse((response) =>
    response.request().method() === "POST" && new URL(response.url()).pathname === "/api/runs"
  );
  await page.locator("#start-run-button").click();
  const { run_id } = await (await started).json();
  await expect(page.locator("#new-run-dialog")).toBeHidden();
  const runLink = page.locator(`.run-button[href$="?run=${run_id}"]`);
  await runLink.click();
  const resume = page.locator("#resume-run-button");
  await expect(page.locator("#run-status")).toHaveText("Discovery needs review");
  await resume.click();
  await expect(page.locator("#pending-research-plan")).toContainText(/albedo/i);
  await page.locator("#approve-research-button").click();
  await expect(resume).toBeEnabled();
  await page.reload();
  await expect(runLink).toHaveAttribute("aria-current", "page");
  await expect(page.locator("#research-notice")).toContainText("Search approved");
  await resume.click();
  await page.locator(".candidate-row", { hasText: "Albedo in urban heat studies" }).click();
  await expect(resume).toBeDisabled();
  await expect(page.locator("#close-discovery-button")).toBeDisabled();
  await expect(page.locator("#research-notice")).toContainText("Review the supplemental candidates");
  for (const [field, value] of Object.entries({
    category: "Albedo", contribution: "Studies albedo in cities.", tags: "albedo", reason: "Relevant"
  })) await page.locator("#candidate-" + field).fill(value);
  await page.locator("#approve-button").click();
  await expect(resume).toBeEnabled();
  await resume.click();
  await expect(page.locator("#run-status")).toHaveText("Completed", { timeout: 15000 });
  await page.locator("#preview-run-button").click();
  await expect(page.locator("#survey-preview")).toContainText("Albedo in urban heat studies");
});

for (const action of ["approve", "decline"]) {
  test(action + " saves exactly the pending plan and requires an explicit resume", async ({ page }) => {
    const { posts, runs } = await mockRun(page);
    await page.goto("/?run=run_heat");
    const plan = page.locator("#pending-research-plan");
    await expect(plan).toContainText(proposal.queries[0]);
    await expect(plan.locator("b")).toHaveCount(0);
    await expect(plan).toContainText(proposal.gaps[0].area);
    const resume = page.locator("#resume-run-button");
    await expect(resume).toBeDisabled();
    await page.locator("#" + action + "-research-button").click();
    await expect(page.locator("#research-notice")).toContainText("Resume");
    await expect(plan).toBeHidden();
    await expect(resume).toBeEnabled();
    expect(posts).toEqual([{
      pathname: "/api/runs/run_heat/research-decision", body: { action, plan_id: proposal.plan_id }
    }]);
    runs.reverse();
    await page.reload();
    await expect(page.locator(".run-button.selected")).toContainText("Urban heat");
    await expect(page).toHaveURL(/\?run=run_heat$/);
    await expect(page.locator("#research-notice")).toContainText(
      action === "approve" ? "Search approved" : "Search declined"
    );
    await resume.click();
    await expect.poll(() => posts[1]).toEqual({ pathname: "/api/runs/run_heat/resume", body: {} });
  });
}

test("a competing approval cannot masquerade as a saved decline", async ({ page }) => {
  const mock = await mockRun(page);
  await page.goto("/?run=run_heat");
  const decline = page.locator("#decline-research-button");
  await expect(decline).toBeEnabled();
  mock.decisionError = true;
  mock.progress.pending_plan = null;
  mock.progress.rounds[0].status = "approved";
  await decline.click();
  await expect(page.locator("#feedback")).toContainText("not applied");
  await expect(page.locator("#research-notice")).toContainText("Approved. Reload");
  await expect(page.locator("#resume-run-button")).toBeDisabled();
  await page.reload();
  await expect(page.locator("#research-notice")).toContainText("Search approved");
  await expect(page.locator("#resume-run-button")).toBeEnabled();
  expect(mock.posts).toHaveLength(1);
});

test("a dropped response is recovered from the matching saved decision", async ({ page }) => {
  const mock = await mockRun(page);
  mock.dropDecisionResponse = true;
  await page.goto("/?run=run_heat");
  await page.locator("#decline-research-button").click();
  await expect(page.locator("#research-notice")).toContainText("Search declined");
  await expect(page.locator("#resume-run-button")).toBeEnabled();
  await expect(page.locator("#feedback")).toBeHidden();
  expect(mock.posts).toHaveLength(1);
});

test("an approval on a different plan cannot confirm this decision", async ({ page }) => {
  const mock = await mockRun(page);
  await page.goto("/?run=run_heat");
  const approve = page.locator("#approve-research-button");
  await expect(approve).toBeEnabled();
  mock.decisionError = true;
  mock.progress.pending_plan = null;
  Object.assign(mock.progress.rounds[0], { status: "approved", plan_id: "another_plan" });
  await approve.click();
  await expect(page.locator("#research-notice")).toContainText("Cannot verify");
  await expect(page.locator("#resume-run-button")).toBeDisabled();
  await expect(page.locator("#feedback")).toContainText("Reload");
  expect(mock.posts).toHaveLength(1);
});

test("a stale decision reloads the current plan and a lost refresh fails closed", async ({ page }) => {
  const mock = await mockRun(page);
  await page.goto("/?run=run_heat");
  const approve = page.locator("#approve-research-button");
  await expect(approve).toBeEnabled();
  mock.progress.pending_plan = { ...proposal, plan_id: "plan_two", queries: ["replacement"] };
  Object.assign(mock.progress.rounds[0], mock.progress.pending_plan);
  mock.decisionError = true;
  await approve.click();
  await expect(page.locator("#feedback")).toContainText("plan changed");
  await expect(page.locator("#pending-research-plan")).toContainText("replacement");
  await expect(page.locator("#resume-run-button")).toBeDisabled();
  mock.decisionError = false;
  mock.failDetail = true;
  await approve.click();
  await expect(page.locator("#feedback")).toContainText("server could not be reached");
  await expect(approve).toBeDisabled();
  await expect(page.locator("#resume-run-button")).toBeDisabled();
  mock.failDetail = false;
  await refresh(page);
  await expect(page.locator("#resume-run-button")).toBeEnabled();
  expect(mock.posts.map((post) => post.body.plan_id)).toEqual(["plan_one", "plan_two"]);
});

test("mobile bilingual progress, results and refresh preserve the literature draft", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  const { run, detail, progress } = await mockRun(page);
  run.current_stage = "awaiting_corpus_approval";
  progress.pending_plan = null;
  Object.assign(progress.rounds[0], {
    status: "completed", added_candidates: 3, added_papers: 1, resolved_gaps: ["Prior gap"]
  });
  detail.outputs = { survey_available: true, survey_markdown: "# Heat <em>survey</em>" };
  detail.evidence = { enabled: true, claims: [{ claim_id: "claim", text: "Cooling effect" }] };
  await page.goto("/?run=run_heat");
  await expect(page.getByRole("tab", { selected: true })).toHaveText("Literature");
  await expect(page.locator("#retry-discovery-button")).toBeHidden();
  await page.getByText("Heat study", { exact: true }).click();
  await page.locator("#candidate-reason").fill("Keep these notes");
  await page.getByRole("tab", { name: "Literature" }).press("ArrowRight");
  await expect(page.locator("#research-budget")).toContainText("Manual");
  await expect(page.locator("#research-usage")).toContainText("Unknown");
  await expect(page.locator("#agent-usage")).toContainText("writer");
  await expect(page.locator("#agent-usage")).toContainText("123");
  await expect(page.locator("#research-rounds")).toContainText("3 candidates added");
  await page.locator("#research-rounds summary").click();
  progress.stop_reason = "cost_unknown";
  await refresh(page);
  await expect(page.locator("#research-stop")).toContainText("API cost unknown");
  await expect(page.locator("#research-rounds li").last()).toHaveText("Prior gap");
  await page.locator("#language-toggle").click();
  await expect(page.getByRole("tab", { selected: true })).toHaveText("研究进度");
  await expect(page.locator("#research-stop")).toContainText("费用未知");
  await expect(page.locator("#research-usage")).toContainText("未知");
  await expect(page.locator("#research-gaps")).toContainText("证据");
  expect(await page.locator("#view-progress").evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  await page.getByRole("tab", { name: "研究结果" }).click();
  await expect(page.locator("#survey-result")).toHaveText(detail.outputs.survey_markdown);
  await page.getByText("Cooling effect", { exact: true }).click();
  await expect(page.locator("#evidence-detail")).toBeVisible();
  await page.locator("#tab-literature").click();
  await expect(page.locator("#candidate-reason")).toHaveValue("Keep these notes");
  await page.locator(".run-button", { hasText: "Legacy" }).click();
  await page.locator("#tab-progress").click();
  await expect(page.locator("#progress-empty")).toBeVisible();
  await expect(page.locator("#research-rounds")).toBeEmpty();
  await expect(page.locator("#agent-usage")).toBeEmpty();
});

test("an already-open discovery retry cannot bypass a new supplemental round", async ({ page }) => {
  const { run, progress, posts } = await mockRun(page);
  run.current_stage = "awaiting_corpus_approval";
  progress.pending_plan = null;
  progress.rounds = [];
  await page.goto("/?run=run_heat");
  await page.locator("#retry-discovery-button").click();
  progress.rounds = [{ ...proposal, status: "screening" }];
  await refresh(page);
  await expect(page.locator('#retry-discovery-form button[type="submit"]')).toBeDisabled();
  await page.locator("#retry-discovery-form").evaluate((form) => form.requestSubmit());
  expect(posts).toEqual([]);
});

test("discovery budget validates limits, allows seedless starts and omits inactive options", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  const { posts } = await mockRun(page);
  await page.goto("/");
  await page.locator("#new-run-button").click();
  await page.locator("#new-run-topic").fill("Trees");
  const mode = page.locator("#new-run-research-mode");
  const start = page.locator("#start-run-button");
  const submit = async () => {
    const done = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/runs"));
    await start.click();
    await done;
    await expect(page.locator("#new-run-error")).toBeVisible();
    return posts.at(-1).body;
  };
  await expect(mode).toHaveValue("off");
  await expect(page.locator("#research-limits")).toBeHidden();
  expect(await submit()).not.toHaveProperty("research_budget");
  await mode.selectOption("manual");
  await page.locator("#new-run-corpus").fill("");
  await refresh(page);
  expect(await submit()).toMatchObject({ corpus_path: "", research_budget: budget });
  await mode.selectOption("auto");
  for (const [key, invalid, valid] of [
    ["max-rounds", "6", "5"], ["max-queries", "1.5", "8"], ["max-results", "0", "50"],
    ["max-revisions", "-1", "0"], ["timeout-minutes", "241", "240"], ["max-cost-usd", "0", "0.02"]
  ]) {
    const input = page.locator("#research-" + key);
    await input.fill(invalid);
    await start.click();
    await expect(input).toBeFocused();
    await input.fill(valid);
  }
  expect(posts).toHaveLength(2);
  expect((await submit()).research_budget).toEqual({
    mode: "auto", max_rounds: 5, max_queries: 8, max_results: 50,
    max_revisions: 0, timeout_minutes: 240, max_cost_usd: 0.02
  });
  await page.locator("#research-max-queries").fill("99");
  await page.locator("#new-run-discover").uncheck();
  await expect(mode).toBeHidden();
  await page.locator("#new-run-corpus").fill("seed.json");
  expect(await submit()).not.toHaveProperty("research_budget");
  expect(await page.locator("#new-run-dialog").evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
});
