const { test, expect } = require("@playwright/test");

const path = "/api/runs/run_heat";
const quote = "Cooling <img src=x onerror=alert(1)> reached 2°C.";
const fingerprints = ["a", "b", "c", "d"].map((char) => char.repeat(64));
const png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";

function passage(document_id, page, chunk_id, grade = "A") {
  return {
    document_id, chunk_id, text: "Observed cooling", page_start: page, page_end: page,
    evidence_grade: grade,
    provenance: [{ page_number: page, source: grade === "A" ? "native" : "ocr", quality: 0.91, ocr: grade === "B" }]
  };
}

function verified(index, ...evidence) {
  return {
    ...result(index, "supported", false), evidence, evidence_pages: evidence.map((row) => row.page_start),
    audit: { evidence_grade: evidence[0].evidence_grade }
  };
}

function result(index, status, blocking = true) {
  return {
    citation_key: "Study" + index, status, blocking, fingerprint: fingerprints[index],
    reason: "Final assessment", evidence_pages: [], evidence: [], audit: {}
  };
}

function claim(id, verifications) {
  return {
    claim_id: id, text: "Heat claim " + id, section: "Urban climate", claim_type: "factual",
    original_text: "Shade helps, but cooling depends on humidity.", clause_index: 1,
    requires_citation: true, citation_keys: verifications.map((item) => item.citation_key),
    blocking: verifications.some((item) => item.blocking), verifications
  };
}

async function setup(page, claims, language = "en") {
  const run = {
    run_id: "run_heat", topic: "Heat", status: "waiting", current_stage: "awaiting_evidence_review"
  };
  const evidence = {
    enabled: true, verification_mode: "hybrid_adjudication", document_count: 3, parsed_document_count: 2,
    claims, claim_count: claims.length
  };
  const progress = { budget: { mode: "manual", max_rounds: 1 }, rounds: [], pending_plan: null };
  const mock = { posts: [], pages: [], evidence, progress, run };
  await page.addInitScript((lang) => {
    localStorage.setItem("literature-review-language", lang);
    window.EventSource = class extends EventTarget {
      constructor() {
        super();
        window.notifyEvidence = () => this.dispatchEvent(new MessageEvent("change", { data: "{}" }));
      }
      close() {}
    };
  }, language);
  await page.route("**/api/**", (route) => {
    const request = route.request();
    const { pathname, searchParams } = new URL(request.url());
    if (pathname.startsWith(path + "/documents/")) {
      const document_id = decodeURIComponent(pathname.split("/").at(-3));
      const page_number = Number(pathname.split("/").at(-1));
      const chunk_id = searchParams.get("chunk_id");
      mock.pages.push({ document_id, page_number, chunk_id });
      const data = {
        document_id, page_number, image: png, page_count: 10, source: "native", quality: null,
        precise: true, highlights: [[0.1, 0.2, 0.5, 0.04]]
      };
      return mock.pageResponse ? mock.pageResponse(route, data) : route.fulfill({ json: data });
    }
    if (request.method() === "POST") {
      const body = request.postDataJSON();
      mock.posts.push({ pathname, body });
      if (pathname === path + "/evidence-decision") {
        if (mock.stale) {
          mock.stale = false;
          claims[0].verifications[0].fingerprint = fingerprints[3];
          return route.fulfill({ status: 409, json: { error: { code: "invalid_request" } } });
        }
        claims.find((row) => row.claim_id === body.claim_id).decision = body;
      } else if (pathname === path + "/import-pdf") {
        claims[0].verifications = mock.imported || [result(0, "not_found")];
        claims[0].verifications[0].fingerprint = fingerprints[2];
        claims[0].decision_history = [claims[0].decision];
        claims[0].decision = null;
      } else {
        return route.fulfill({ status: 400, json: { error: { code: "invalid_request" } } });
      }
      return route.fulfill({ json: { evidence } });
    }
    if (pathname === "/api/jobs" || pathname === path + "/candidates") return route.fulfill({ json: [] });
    if (pathname === "/api/runs") return route.fulfill({ json: [run] });
    if (pathname === path && mock.failDetail) {
      return route.fulfill({ status: 503, json: { error: { code: "network_error" } } });
    }
    if (pathname === path) return route.fulfill({ json: { run, evidence, research_progress: progress } });
    return route.abort();
  });
  return mock;
}

async function openReview(page, name = "Evidence Review") {
  await page.goto("/?run=run_heat");
  await expect(page.getByRole("tab")).toHaveCount(5);
  await page.getByRole("tab", { name }).click();
  await expect(page.locator("#evidence-body tr").first()).toBeVisible();
}

async function refresh(page) {
  await page.waitForFunction(() => Boolean(window.notifyEvidence));
  const done = page.waitForResponse("**" + path);
  await page.evaluate(() => window.notifyEvidence());
  await done;
}

test("review verified excerpts, filter worst verdict and explicitly request a search", async ({ page }) => {
  const partial = result(0, "partially_supported");
  partial.evidence_pages = [7, 8];
  partial.evidence = [{ chunk_id: "chunk_one", text: "Observation: " + quote, page_start: 7, page_end: 8 }];
  partial.audit = {
    deterministic_status: "uncertain", deterministic_reason: "Numerical mismatch",
    passage_checks: [{ chunk_id: "chunk_one", status: "uncertain", reason: "Check the units" }],
    semantic_status: "supported", semantic_reason: "<b>Semantic reading</b>",
    adjudication_status: "partially_supported", adjudication_reason: "Scope is narrower",
    quotes: [{ chunk_id: "chunk_one", text: quote }]
  };
  const mock = await setup(page, [
    claim("gap", [partial, result(1, "not_found"), result(2, "supported", false)]),
    claim("ok", [result(3, "supported", false)])
  ]);
  mock.evidence.metrics = {
    coverage: 0.5, supported: 1, total: 2, conflict_count: 0, status_counts: { supported: 1, not_found: 1 }
  };
  await openReview(page);
  await expect(page.locator("#evidence-mode")).toHaveText("Hybrid with adjudication");
  await expect(page.locator("#evidence-metrics")).toContainText("50%");
  await expect(page.locator("#evidence-status-counts")).toContainText("Not found: 1");
  await page.locator("#evidence-filter").selectOption("not_found");
  const rows = page.locator("#evidence-body tr");
  await expect(rows).toHaveCount(1);
  await rows.press("Enter");
  const detail = page.locator("#evidence-detail");
  for (const text of ["Urban climate", "Clause 2", "Shade helps", "Pages 7–8", "Numerical mismatch",
    "<b>Semantic reading</b>", "Scope is narrower", "Observation:", "Check the units"]) {
    await expect(detail).toContainText(text);
  }
  await expect(detail.locator(".exact-quote")).toHaveText(quote);
  await expect(detail.locator("img, b")).toHaveCount(0);
  await expect(page.locator("#resume-run-button")).toBeDisabled();
  await expect(page.locator("#accept-risk-button")).toBeHidden();
  await expect(page.locator("#acknowledge-conflict-button")).toBeHidden();
  await page.locator("#evidence-decision-reason").fill("Check other climates");
  await page.getByRole("button", { name: "Request search" }).click();
  await expect(page.locator("#resume-run-button")).toBeEnabled();
  await expect(detail).toContainText("Select Resume");
  expect(mock.posts).toEqual([{ pathname: path + "/evidence-decision", body: {
    claim_id: "gap", action: "request_search", reason: "Check other climates",
    verification_fingerprints: fingerprints.slice(0, 2)
  } }]);
});

test("narrow Chinese review acknowledges a supported conflict without resuming", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  const supported = result(0, "supported");
  supported.reason = "Potential disagreement. Compare datasets, models, metrics and experimental conditions.";
  supported.audit.conflicts = [{
    citation_key: "Source".repeat(20), claim_id: "other", reason: supported.reason, kind: "direction"
  }, {
    citation_key: "Study2", claim_id: "another", reason: "温度变化幅度不同", kind: "value"
  }];
  const mock = await setup(page, [claim("conflict", [supported])], "zh-CN");
  await openReview(page, "证据审查");
  await page.locator("#evidence-filter").selectOption("conflicts");
  await page.locator("#evidence-body tr").click();
  const detail = page.locator("#evidence-detail");
  await expect(detail).toContainText("变化方向不同");
  await expect(detail).toContainText("数值不同");
  await expect(detail).toContainText("研究结果可能存在分歧");
  await expect(detail).not.toContainText(/Potential disagreement|direction|value/);
  await page.locator("#language-toggle").click();
  await expect(detail).toContainText("Different directions");
  await expect(detail).toContainText(supported.reason);
  await expect(detail).toContainText("温度变化幅度不同");
  await page.locator("#language-toggle").click();
  for (const selector of [".view-tabs", "#view-evidence", ".evidence-table-wrap", "#evidence-detail"]) {
    expect(await page.locator(selector).evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  }
  await expect(page.locator("#request-search-button")).toBeHidden();
  await page.locator("#evidence-decision-reason").fill("不同研究条件");
  await page.getByRole("button", { name: "确认冲突" }).click();
  await expect(page.locator("#resume-run-button")).toBeEnabled();
  expect(mock.posts).toEqual([{ pathname: path + "/evidence-decision", body: {
    claim_id: "conflict", action: "acknowledge_conflict", reason: "不同研究条件",
    verification_fingerprints: [fingerprints[0]]
  } }]);
});

test("a saved search can be replaced even before a failed resume or after a timeout", async ({ page }) => {
  const gap = claim("gap", [result(0, "not_found")]);
  gap.decision = { action: "request_search", decision_id: "search1", reason: "Try replication" };
  const mock = await setup(page, [gap]);
  mock.progress.budget.timeout_minutes = 1;
  mock.progress.stop_reason = "gaps_resolved";
  mock.progress.usage = { active_ms: 59999 };
  await openReview(page);
  await page.locator("#evidence-body tr").click();
  const revise = page.locator("#require-revision-button");
  const resume = page.locator("#resume-run-button");
  await expect(revise).toBeVisible();
  await expect(revise).toBeEnabled();
  await expect(resume).toBeEnabled();
  await expect(page.locator("#request-search-button")).toBeHidden();
  await page.locator("#evidence-decision-reason").fill("Narrow the claim instead");
  mock.progress.usage.active_ms = 60000;
  await refresh(page);
  await expect(page.locator("#evidence-notice")).toContainText("Time limit reached");
  await expect(page.locator("#evidence-notice")).not.toContainText("Select Resume");
  await expect(resume).toBeDisabled();
  await page.locator("#evidence-filter").selectOption("blocking");
  await expect(page.locator("#evidence-body tr")).toContainText("Needs review");
  await revise.click();
  await expect(resume).toBeEnabled();
  await expect(revise).toBeHidden();
  expect(mock.posts).toEqual([{ pathname: path + "/evidence-decision", body: {
    claim_id: "gap", action: "require_revision", reason: "Narrow the claim instead",
    verification_fingerprints: [fingerprints[0]]
  } }]);
});

test("automatic search respects active time and known cost under a cap", async ({ page }) => {
  const mock = await setup(page, [claim("gap", [result(0, "partially_supported")])]);
  mock.progress.budget = { mode: "auto", max_rounds: 2, timeout_minutes: 1, max_cost_usd: 2 };
  mock.progress.usage = { active_ms: 59999, cost_usd: 1.99 };
  await openReview(page);
  await page.locator("#evidence-body tr").click();
  const search = page.locator("#request-search-button");
  await expect(search).toBeVisible();
  for (const [active_ms, cost_usd, message] of [
    [59999, null, "API cost unknown"], [59999, 2, "Cost cap reached"], [60000, 1, "Time limit reached"]
  ]) {
    mock.progress.usage = { active_ms, cost_usd };
    await refresh(page);
    await expect(page.locator("#evidence-notice")).toContainText(message);
    await expect(search).toBeHidden();
    await expect(page.locator("#require-revision-button")).toBeEnabled();
  }
  mock.progress.budget.max_cost_usd = null;
  mock.progress.usage = { active_ms: 59999, cost_usd: null };
  await refresh(page);
  await expect(search).toBeVisible();
  expect(mock.posts).toEqual([]);
});

test("the second evidence revision closes revision only, including after a live refresh", async ({ page }) => {
  const mock = await setup(page, [
    claim("contradiction", [result(0, "contradicted")]), claim("gap", [result(1, "not_found")])
  ]);
  mock.run.revision_count = 1;
  mock.progress.budget.max_revisions = 0;
  await openReview(page);
  await page.locator("#evidence-body tr").first().click();
  await expect(page.locator("#require-revision-button")).toBeVisible();
  mock.run.revision_count = 2;
  await refresh(page);
  await expect(page.locator("#evidence-notice")).toContainText("used both evidence revisions");
  await expect(page.locator("#evidence-decision-form")).toBeHidden();
  await expect(page.locator("#resume-run-button")).toBeDisabled();
  await page.locator("#language-toggle").click();
  await expect(page.locator("#evidence-notice")).toContainText("已用完两次证据修订机会");
  await page.locator("#evidence-body tr").last().click();
  await expect(page.locator("#require-revision-button")).toBeHidden();
  await expect(page.locator("#require-revision-button")).toBeDisabled();
  await page.locator("#evidence-decision-reason").fill("需要其他研究");
  await page.locator("#evidence-decision-form").evaluate((form) => form.requestSubmit());
  expect(mock.posts).toEqual([]);
  await page.getByRole("button", { name: "请求补充检索" }).click();
  await expect(page.locator("#evidence-detail .evidence-history-note")).toContainText("需要其他研究");
  expect(mock.posts.map((post) => post.body.action)).toEqual(["request_search"]);
});

test("stale decisions refresh, and a failed refresh or exhausted budget prevents search", async ({ page }) => {
  const mock = await setup(page, [claim("gap", [result(0, "not_found")])]);
  mock.stale = true;
  await openReview(page);
  await page.locator("#evidence-body tr").click();
  const reason = page.locator("#evidence-decision-reason");
  const search = page.locator("#request-search-button");
  await reason.fill("First assessment");
  await search.click();
  await expect(page.locator("#evidence-notice")).toContainText("Evidence changed");
  await expect(reason).toHaveValue("");
  await expect(page.locator("#resume-run-button")).toBeDisabled();
  await reason.fill("Updated assessment");
  mock.failDetail = true;
  await refresh(page);
  await expect(search).toBeDisabled();
  await expect(page.locator("#require-revision-button")).toBeDisabled();
  mock.failDetail = false;
  mock.progress.rounds.push({ status: "completed", round: 1, plan_id: "previous" });
  await refresh(page);
  await expect(search).toBeHidden();
  await expect(reason).toHaveValue("Updated assessment");
  await page.locator("#require-revision-button").click();
  await expect(page.locator("#resume-run-button")).toBeEnabled();
  expect(mock.posts.map((post) => post.body.verification_fingerprints)).toEqual([
    [fingerprints[0]], [fingerprints[3]]
  ]);
});

test("PDF import supersedes risk acceptance and binds the next decision to the new verification", async ({ page }) => {
  const mock = await setup(page, [claim("missing", [result(0, "full_text_unavailable")])]);
  mock.progress.budget.mode = "off";
  await openReview(page);
  await page.locator("#evidence-body tr").click();
  await page.locator("#evidence-decision-reason").fill("No PDF");
  await page.locator("#accept-risk-button").click();
  await expect(page.locator("#resume-run-button")).toBeEnabled();
  await page.locator("#pdf-import-path").fill("/mock/heat.pdf");
  await page.locator("#import-pdf-button").click();
  await expect(page.locator("#evidence-detail")).toContainText("no longer applies");
  await expect(page.locator("#accept-risk-button")).toBeHidden();
  await expect(page.locator("#request-search-button")).toBeHidden();
  await expect(page.locator("#resume-run-button")).toBeDisabled();
  await page.locator("#evidence-decision-reason").fill("Narrow the wording");
  await page.locator("#require-revision-button").click();
  await expect(page.locator("#resume-run-button")).toBeEnabled();
  expect(mock.posts[1]).toEqual({ pathname: path + "/import-pdf", body: {
    citation_key: "Study0", pdf_path: "/mock/heat.pdf"
  } });
  expect(mock.posts[2].body.verification_fingerprints).toEqual([fingerprints[2]]);
});

test("desktop pairs a claim with its exact PDF passage and preserves navigation on an unchanged poll", async ({ page }) => {
  await page.setViewportSize({ width: 1320, height: 900 });
  const mock = await setup(page, [
    claim("first", [
      verified(0, passage("doc1", 3, "chunk+one"), passage("doc1", 7, "chunk_two")),
      verified(1, passage("doc2", 1, "chunk_three", "B"))
    ]),
    claim("second", [verified(2, passage("doc3", 9, "chunk_four"))])
  ]);
  mock.pageResponse = (route, data) => route.fulfill({ json: {
    ...data, precise: data.page_number !== 8,
    ...(data.document_id === "doc2" ? { source: "ocr", quality: 0.91 } : {})
  } });
  await openReview(page);
  const rows = page.locator("#evidence-body tr");
  await rows.first().click();
  const viewer = page.locator("#pdf-viewer");
  const mark = viewer.locator(".pdf-highlight");
  const sheet = page.locator("#pdf-sheet");
  const field = page.locator("#pdf-page");
  await expect(mark).toHaveCount(1);
  expect(mock.pages).toEqual([{ document_id: "doc1", page_number: 3, chunk_id: "chunk+one" }]);
  const detail = await page.locator("#evidence-detail").boundingBox();
  expect((await viewer.boundingBox()).x).toBeGreaterThanOrEqual(detail.x + detail.width);
  await expect(page.locator(".evidence-grade")).toHaveText(["Grade A · Native text", "Grade B · Accepted OCR"]);
  await page.locator(".open-pdf").nth(1).click();
  await expect(field).toHaveValue("7");
  await expect(mark).toBeVisible();
  expect(mock.pages.at(-1)).toEqual({ document_id: "doc1", page_number: 7, chunk_id: "chunk_two" });
  await page.locator("#pdf-zoom-in").click();
  await expect(page.locator("#pdf-fit")).toHaveText("125%");
  const frame = await sheet.boundingBox();
  const rect = await mark.boundingBox();
  expect((rect.x - frame.x) / frame.width).toBeCloseTo(0.1);
  expect((rect.y - frame.y) / frame.height).toBeCloseTo(0.2);
  expect(rect.width / frame.width).toBeCloseTo(0.5);
  expect(rect.height / frame.height).toBeCloseTo(0.04);
  await page.locator("#pdf-next").click();
  await expect(viewer).toContainText("No precise highlight");
  await expect(mark).toHaveCount(0);
  await refresh(page);
  await expect(field).toHaveValue("8");
  await expect(page.locator("#pdf-fit")).toHaveText("125%");
  await page.locator("#pdf-source").selectOption("2");
  await expect(viewer).toContainText("OCR · Quality: 0.91");
  await expect(page.locator("#pdf-prev")).toBeDisabled();
  await field.fill("10");
  await field.press("Enter");
  await expect(page.locator("#pdf-next")).toBeDisabled();
  await rows.last().click();
  await expect(viewer.locator("img")).toHaveAttribute("alt", "Study2, page 9");
  await page.locator("#pdf-close").click();
  const count = mock.pages.length;
  await rows.first().click();
  await expect(viewer).toBeHidden();
  await expect(page.locator("#evidence-text-only")).toBeChecked();
  await page.locator(".open-pdf").nth(1).click();
  await expect(mark).toBeVisible();
  expect(mock.pages.slice(count)).toEqual([{ document_id: "doc1", page_number: 7, chunk_id: "chunk_two" }]);
  for (const view of ["literature", "plan", "progress", "results"]) {
    await page.locator("#tab-" + view).click();
    await expect(page.locator("#view-" + view)).toBeVisible();
    await expect(page.locator("#candidate-detail")).toBeVisible({ visible: view === "literature" });
    await expect(sheet.locator("img")).toHaveCount(0);
  }
});

test("busy renders retry twice at most and never retry a superseded page", async ({ page }) => {
  const mock = await setup(page, [claim("busy", [verified(0, passage("doc1", 1, "chunk_one"))])]);
  let thirdPageBusy = true;
  mock.pageResponse = (route, data) => {
    if (data.page_number === 2 || data.page_number === 4 || (data.page_number === 3 && thirdPageBusy)) {
      if (data.page_number === 3) thirdPageBusy = false;
      return route.fulfill({ status: 503, headers: { "Retry-After": "1" },
        json: { error: { code: "pdf_viewer_busy" } } });
    }
    return route.fulfill({ json: data });
  };
  await openReview(page);
  await page.locator("#evidence-body tr").click();
  const next = page.locator("#pdf-next");
  const busy = page.waitForResponse((response) => response.status() === 503);
  await next.click();
  await busy;
  await next.click();
  await expect(page.locator("#pdf-sheet img")).toHaveAttribute("alt", "Study0, page 3");
  await next.click();
  await expect(page.locator("#pdf-retry")).toBeVisible();
  expect(mock.pages.map((item) => item.page_number)).toEqual([1, 2, 3, 3, 4, 4, 4]);
});

test("persisted pages restore pending PDF navigation and reconnect live evidence", async ({ page }) => {
  const row = claim("restore", [verified(0, passage("doc1", 1, "chunk_one"))]);
  const mock = await setup(page, [row]);
  let release;
  const delayed = new Promise((resolve) => { release = resolve; });
  mock.pageResponse = async (route, data) => {
    if (mock.pages.length === 2) await delayed;
    await route.fulfill({ json: data });
  };
  await openReview(page);
  await page.locator("#evidence-body tr").click();
  await page.locator("#pdf-zoom-in").click();
  await page.locator("#pdf-next").click();
  await expect.poll(() => mock.pages.length).toBe(2);
  await page.waitForFunction(() => Boolean(window.notifyEvidence));
  await page.evaluate(() => {
    window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
    window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  });
  release();
  const image = page.locator("#pdf-sheet img");
  await expect(image).toHaveAttribute("alt", "Study0, page 2");
  await expect(page.locator("#pdf-fit")).toHaveText("125%");
  expect(mock.pages.map((item) => item.page_number)).toEqual([1, 2, 2]);
  row.verifications = [verified(0, passage("doc2", 6, "chunk_two"))];
  await refresh(page);
  await expect(image).toHaveAttribute("alt", "Study0, page 6");
});

test("mobile Chinese PDF view fits, rejects mismatched pages and shows lower grades without invented boxes", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  const lower = ["C", "D", "E"].map((grade, i) => ({
    ...result(i + 1, "not_found"), audit: { evidence_grade: grade }
  }));
  const mock = await setup(page, [
    claim("scan", [verified(0, passage("scan", 4, null, "B"))]), claim("other", lower)
  ], "zh-CN");
  mock.pageResponse = (route, data) => route.fulfill({ json: {
    ...data, document_id: mock.pages.length === 1 ? "wrong" : data.document_id,
    source: "ocr", quality: 0, highlights: [[-1, 0, 1, 1], [0.8, 0, 0.5, 1], [0, 1, 0, 0]]
  } });
  await openReview(page, "证据审查");
  await page.locator("#evidence-body tr").first().click();
  const viewer = page.locator("#pdf-viewer");
  await expect(viewer).toContainText("无法显示此页");
  await expect(viewer.locator("img")).toHaveCount(0);
  await page.locator("#pdf-retry").click();
  await expect(viewer).toContainText("质量：0.00");
  await expect(viewer).toContainText("未显示高亮");
  await expect(viewer.locator(".pdf-highlight")).toHaveCount(0);
  expect(mock.pages.at(-1).chunk_id).toBeNull();
  await page.locator("#pdf-zoom-in").click();
  for (const id of ["view-evidence", "evidence-workspace", "pdf-viewer", "evidence-detail"]) {
    expect(await page.locator("#" + id).evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  }
  await page.locator("#language-toggle").click();
  await expect(viewer).toContainText("No precise highlight");
  await page.locator("#evidence-body tr").last().click();
  await expect(viewer).toBeHidden();
  await expect(page.locator(".evidence-grade")).toHaveText([
    "Grade C · Abstract", "Grade D · Metadata", "Grade E · Unavailable"
  ]);
});

test("a late PDF cannot overwrite refreshed evidence and an import invalidates the same page URL", async ({ page }) => {
  const old = verified(1, passage("old", 2, "before"));
  const current = verified(1, passage("new", 6, "after"));
  const missing = result(0, "full_text_unavailable");
  const row = claim("reload", [old, missing]);
  const mock = await setup(page, [row]);
  mock.imported = [current];
  let release;
  const delayed = new Promise((resolve) => { release = resolve; });
  mock.pageResponse = async (route, data) => {
    if (data.document_id === "old") await delayed;
    await route.fulfill({ json: { ...data, precise: mock.posts.length === 0 } });
  };
  await openReview(page);
  await page.locator("#evidence-body tr").click();
  await expect.poll(() => mock.pages.length).toBe(1);
  row.verifications = [current, missing];
  await refresh(page);
  const image = page.locator("#pdf-sheet img");
  await expect(image).toHaveAttribute("alt", "Study1, page 6");
  release();
  await page.locator("#pdf-import-path").fill("/mock/second.pdf");
  await page.locator("#import-pdf-button").click();
  await expect(page.locator("#pdf-status")).toContainText("No precise highlight");
  await expect(image).toHaveAttribute("alt", "Study1, page 6");
  expect(mock.pages.map((item) => item.document_id)).toEqual(["old", "new", "new"]);
  mock.failDetail = true;
  await refresh(page);
  await expect(image).toHaveCount(0);
  await expect(page.locator("#pdf-viewer")).toBeHidden();
});

test("new runs disclose hybrid sharing and default to deterministic only with full text", async ({ page }) => {
  const mock = await setup(page, []);
  await page.goto("/?run=run_heat");
  await page.locator("#new-run-button").click();
  await page.locator("#new-run-topic").fill("Heat");
  await page.locator("#new-run-corpus").fill("seed.json");
  const fullText = page.locator("#new-run-full-text");
  const mode = page.locator("#new-run-verification-mode");
  const ocr = page.locator("#new-run-ocr");
  const language = page.locator("#new-run-ocr-language");
  async function submit() {
    const done = page.waitForResponse((response) => response.request().method() === "POST"
      && response.url().endsWith("/api/runs"));
    await page.locator("#start-run-button").click();
    await done;
    await expect(page.locator("#new-run-error")).toBeVisible();
    return mock.posts.at(-1).body;
  }
  await expect(mode).toBeHidden();
  await expect(ocr).toBeHidden();
  await fullText.check();
  await expect(ocr).not.toBeChecked();
  await expect(language).toBeHidden();
  await expect(mode).toHaveValue("deterministic");
  await expect(page.locator("#verification-disclosure")).toContainText("configured model provider");
  const initial = await submit();
  expect(initial).toMatchObject({ full_text: true, verification_mode: "deterministic" });
  expect(initial).not.toHaveProperty("ocr");
  expect(initial).not.toHaveProperty("ocr_language");
  await ocr.check();
  await expect(language).toHaveValue("eng");
  for (const value of ["eng", "chi_sim", "eng+chi_sim"]) {
    await language.selectOption(value);
    expect(await submit()).toMatchObject({ full_text: true, ocr: true, ocr_language: value });
  }
  await mode.selectOption("hybrid_adjudication");
  expect(await submit()).toMatchObject({ full_text: true, verification_mode: "hybrid_adjudication" });
  await fullText.uncheck();
  await expect(mode).toBeDisabled();
  await expect(ocr).toBeDisabled();
  await expect(language).toBeDisabled();
  const disabled = await submit();
  for (const key of ["verification_mode", "ocr", "ocr_language"]) expect(disabled).not.toHaveProperty(key);
  await fullText.check();
  await expect(ocr).not.toBeChecked();
  await expect(mode).toHaveValue("deterministic");
});
