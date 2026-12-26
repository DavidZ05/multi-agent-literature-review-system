(() => {
  "use strict";

  const messages = {
    "en": {
      brand: "Literature Review Workbench", workbenchActions: "Workbench actions",
      events: "Events", previewSurvey: "Preview survey", downloadSurvey: "Download Markdown",
      exportRun: "Export audit ZIP", resumeRun: "Resume", closeDiscovery: "Close discovery",
      cancelRun: "Cancel run", deleteRun: "Delete run", newRun: "New discovery run",
      researchRuns: "Research runs",
      runViews: "Run views", literature: "Literature", researchProgress: "Research progress", results: "Results",
      noPlan: "No saved plan is available for this run.", noProgress: "No research progress recorded.",
      survey: "Survey", noSurvey: "The survey is not available yet.",
      researchMode: "Supplemental research", researchBudget: "Supplemental research budget",
      mode_off: "Off", mode_manual: "Manual: ask before each search round",
      mode_auto: "Auto: preauthorize searches only",
      max_rounds: "Max rounds", max_queries: "Queries per round", max_results: "Results per query",
      max_revisions: "Max revisions", timeout_minutes: "Timeout (minutes)", max_cost_usd: "Cost cap (USD)",
      noCap: "No cap", costHint: "The optional cap applies only to supplemental rounds. Unknown API pricing or usage blocks further rounds when capped.",
      invalidCost: "Enter a positive USD amount or leave the cap blank.",
      awaiting_research_approval: "Research approval", supplemental_discovery: "Supplemental discovery",
      awaiting_corpus_approval: "Corpus approval", awaiting_evidence_review: "Evidence review",
      created: "Created", planning: "Planning", discovering: "Discovering",
      acquiring_documents: "PDF acquisition", indexing_evidence: "Evidence indexing", claim_verification: "Claim verification",
      executor_human_research_approval: "Research approval", executor_supplemental_discovery: "Supplemental discovery",
      researchApproval: "Review search plan · Round {number}", approveResearch: "Approve search",
      declineResearch: "Decline", decisionHint: "Saving a decision does not start a job.",
      researchApproved: "Search approved. Select Resume to run the search.",
      researchDeclined: "Search declined. Select Resume to continue without searching.",
      researchConflict: "Your decision was not applied. Saved decision: {status}. Reload and review Research progress before resuming.",
      researchUnknown: "Cannot verify the saved decision for this plan. Reload and check Research progress before resuming.",
      reviewSupplement: "Review the supplemental candidates before continuing. Discovery retry is unavailable.",
      researchChanged: "The plan changed. Review the current search plan before deciding.",
      researchUnconfirmed: "The plan is still pending. Check its details before deciding again.",
      research_approval_required: "Approve or decline the search plan before resuming.",
      rounds: "Supplemental rounds", roundNumber: "Round {number}", noRounds: "No supplemental rounds yet.",
      roundCounts: "{candidates} candidates added · {papers} papers added",
      gaps: "Target gaps", resolvedGaps: "Resolved gaps", currentGaps: "Open gaps", noGaps: "No open gaps recorded.",
      gap_evidence: "Evidence", gap_writing: "Writing", gap_full_text: "Full text", gap_conflict: "Conflict",
      declined: "Declined", searching: "Searching", screening: "Screening", stopped: "Stopped",
      stopReason: "Stop reason", stop_declined: "Search declined", stop_no_new_evidence: "No new evidence",
      stop_gaps_resolved: "Gaps resolved", stop_no_new_queries: "No new queries",
      stop_provider_failure: "Provider failure", stop_round_limit: "Round limit reached",
      stop_no_improvement: "No improvement", stop_timeout: "Time limit reached",
      stop_cost_limit: "Cost cap reached", stop_cost_unknown: "API cost unknown under the cap",
      usage: "Run usage", agentUsage: "Usage by agent", active_ms: "Active time", waiting_ms: "Waiting time",
      calls: "Calls", retries: "Retries", failures: "Failures", reused: "Reused", duration_ms: "Duration",
      input_tokens: "Input tokens", output_tokens: "Output tokens", cost_usd: "Cost (USD)",
      localStorage: "Local storage", database: "Database", artifacts: "Artifacts",
      liveUpdates: "Live updates", streamConnected: "Connected", streamReconnecting: "Reconnecting",
      runtimeBackend: "Backend", runtimeModel: "Model",
      runtimeExecutor: "Current executor", runtimeError: "Last safe error",
      backend_deterministic: "Deterministic", backend_api: "API",
      model_deterministic: "Local rules", model_multiple_models: "Multiple models",
      model_api_configured: "API configured", error_none: "None",
      executor_workflow_planner: "Workflow planner",
      executor_literature_discovery: "Literature discovery",
      executor_screening_agent: "Screening agent",
      executor_human_approval: "Human approval",
      executor_document_acquisition: "PDF acquisition",
      executor_evidence_indexing: "Evidence indexing",
      executor_claim_verification: "Claim verification",
      executor_human_evidence_review: "Human evidence review",
      executor_evaluation_reflection: "Evaluation and reflection",
      executor_model_agent_loop: "Model-backed agent loop",
      executor_deterministic_agent_loop: "Deterministic agent loop",
      executor_workflow_engine: "Workflow engine", executor_completed: "Completed",
      retryable_api_failure: "Retryable API failure",
      permanent_api_failure: "Permanent API failure",
      retryable_workflow_failure: "Retryable workflow failure",
      workflow_failure: "Workflow failure",
      loadingRuns: "Loading research runs...", loadingDetail: "Loading run details...",
      noRuns: "No research runs yet.", createFirstRun: "Create the first run",
      retry: "Retry", candidates: "Candidates", candidateFilters: "Candidate filters",
      candidateTable: "Discovered literature candidates", paper: "Paper", year: "Year",
      source: "Source", score: "Score", status: "Status", noCandidates: "No candidates match this filter.",
      discoveryEmptyTitle: "Discovery completed with no approval candidates.",
      discoveryEmptyHint: "No papers are ready for approval. Review the discovery summary, then retry discovery or continue with the seed corpus.",
      discoverySummaryTitle: "Discovery summary", discoveryReview: "Discovery needs review",
      retryDiscovery: "Retry discovery", retryDiscoveryHint: "Runs another discovery attempt in this research run. Existing candidates and decisions are preserved.",
      runDiscoveryAttempt: "Run discovery attempt", discoveryRetryQueued: "Discovery retry queued.",
      customQueries: "Custom queries", customQueriesPlaceholder: "One exact scholarly query per line",
      customQueriesHint: "Optional. Enter one exact scholarly query per line; leave blank to use four generated queries.",
      retryQueryHint: "Edit the generated suggestions or enter one exact query per line.",
      queryRequired: "Enter no more than eight queries, one per line.",
      funnelRaw: "Retrieved", funnelNormalized: "Normalized", funnelDeduplicated: "Deduplicated",
      funnelScreened: "Screened", funnelNew: "New candidates", discoveryAttempts: "Attempts",
      attemptSummary: "Attempt {number} · {status} · {providers}",
      continueSeedCorpus: "Continue with seed corpus",
      empty_corpus: "No seed or approved papers. Retry discovery and approve at least one paper.",
      discoveryIssue_empty_corpus: "No approved papers",
      discoveryMessage_empty_corpus: "This run has no seed papers or approved candidates.",
      recommendation_approve_or_retry: "Approve at least one paper and resolve all pending candidates. If none are pending, retry discovery.",
      discoveryIssue_ok: "Discovery ready",
      discoveryIssue_not_run: "Discovery not run",
      discoveryIssue_running: "Discovery running",
      discoveryIssue_zero_candidates: "No approval candidates",
      discoveryIssue_partial_provider_failure: "Provider warning",
      discoveryIssue_provider_failure: "Discovery provider failure",
      discoveryMessage_ok: "Discovery found candidate papers for human screening.",
      discoveryMessage_not_run: "This run did not use automatic literature discovery.",
      discoveryMessage_running: "Automatic discovery is still running. Provider results and candidate counts may change while the job is active.",
      discoveryMessage_zero_candidates: "Automatic discovery ran, but no provider result survived deduplication and screening. The workflow is paused so you can review the cause before drafting.",
      discoveryMessage_zero_candidates_completed: "Automatic discovery ran, but no provider result survived deduplication and screening. This older run already completed; new zero-candidate runs pause for review before drafting.",
      discoveryMessage_partial_provider_failure: "Discovery found candidates, but at least one provider failed or was rate limited. Review the provider details before continuing.",
      discoveryMessage_provider_failure: "The selected providers did not return a usable response. Adjust the providers or queries, then retry this run.",
      providerSummary: "{provider}: {queries} queries, {results} results, {failures} failures",
      providerError_rate_limited: "Latest error: rate limited. Add an API key or retry later.",
      providerError_network_unavailable: "Latest error: network unavailable. Retry later.",
      providerError_timeout: "Latest error: timeout. Retry later.",
      providerError_provider_error: "Latest error: provider request failed.",
      providerErrors: "Observed errors: {errors}",
      providerErrorLabel_rate_limited: "rate limited",
      providerErrorLabel_network_unavailable: "network unavailable",
      providerErrorLabel_timeout: "timeout",
      providerErrorLabel_provider_error: "provider request failed",
      recommendation_broaden_topic: "Use a more specific scholarly query or broaden the topic wording.",
      recommendation_increase_max_results: "Increase the maximum results per query.",
      recommendation_try_arxiv_only: "Try arXiv only if Semantic Scholar is rate limited.",
      recommendation_review_seed_corpus: "Review the seed corpus; it may not match the research topic.",
      recommendation_configure_semantic_scholar_key: "Configure SEMANTIC_SCHOLAR_API_KEY for a higher Semantic Scholar quota.",
      recommendation_retry_discovery_later: "Retry discovery after the provider or network recovers.",
      recommendation_continue_with_seed_corpus: "Continue only if drafting from the current seed corpus is intentional.",
      selectCandidate: "Select a candidate", selectCandidateHint: "Candidate metadata and decisions appear here.",
      detailLoadFailed: "Run details unavailable",
      abstractEvidence: "Abstract evidence", screeningRecommendation: "Screening recommendation",
      identifiers: "Identifiers and sources", approvalMetadata: "Approval metadata",
      category: "Category", contribution: "Contribution", tags: "Tags",
      decisionReason: "Decision reason", approve: "Approve", defer: "Defer", reject: "Reject",
      equivalentCli: "Equivalent CLI:", close: "Close", topic: "Topic", runId: "Run ID",
      corpusPath: "Corpus path", deletePermanently: "Delete permanently",
      deleteRunScope: "SQLite history and run artifacts will be removed.",
      deleteRunUnaffected: "The seed corpus and shared provider cache are unaffected.",
      enableDiscovery: "Discover additional literature", providers: "Providers",
      enableFullText: "Download PDFs and verify claims against full text",
      enableOcr: "Use OCR for scanned pages", ocrLanguage: "OCR language",
      ocrEnglish: "English", ocrChinese: "Simplified Chinese", ocrBoth: "English + Simplified Chinese",
      textOnly: "Text only", pdfViewer: "Source PDF", pdfSource: "Source passage",
      openPdf: "View in PDF", pageNumber: "Page number", previousPage: "Previous page", nextPage: "Next page",
      zoomIn: "Zoom in", zoomOut: "Zoom out", fitWidth: "Fit to width", retryPage: "Retry page",
      pageLoading: "Loading page {number}…", pageFailed: "This page could not be displayed.",
      pageAlt: "{citation}, page {number}", pdfQuality: "Quality: {value}",
      pdf_native: "Native text", pdf_ocr: "OCR", pdf_unavailable: "Text unavailable",
      pagePrecise: "Passage highlighted", pageImprecise: "No precise highlight available on this page.",
      evidenceGrade: "Grade {grade}", grade_A: "Native text", grade_B: "Accepted OCR",
      grade_C: "Abstract", grade_D: "Metadata", grade_E: "Unavailable", noGrade: "Not graded",
      maxResults: "Maximum results per query", startRun: "Start run",
      reviewProfile: "Review profile", profile_memory: "Memory", profile_general: "General", profile_custom: "Custom",
      discoveryOnly: "Optional. Leave blank to use only papers found by discovery.",
      corpusRequired: "A corpus path is required when discovery is off.",
      previewPlan: "Preview plan", generatingPlan: "Generating plan...", discardPlan: "Discard plan",
      researchPlan: "Research plan", planApproval: "I approve this research plan.",
      planHint: "One item per line. All fields are required.",
      planTopic: "Enter a topic of 1 to 250 characters.",
      planRequired: "Preview and approve the research plan before starting.",
      planInvalid: "Check the plan and run settings, then try again.",
      planEmpty: "Enter at least one item in each field.",
      planQueries: "Use up to 8 queries, each at most 300 characters.",
      planSections: "Use 3 to 16 unique titles (up to 120 characters each, no #). Start with Abstract and end with References.",
      fixedSections: "The Memory profile uses a fixed outline.",
      questions: "Research questions", keywords: "Keywords", queries: "Search queries",
      inclusion_criteria: "Inclusion criteria", exclusion_criteria: "Exclusion criteria",
      sections: "Section titles", rubric: "Evaluation rubric",
      agentTimeline: "Agent timeline", noAgentEvents: "No agent activity yet",
      reportInputs: "Input reports", citation_audit: "Citation audit", domain_review: "Domain review",
      structure_review: "Structure review", review_synthesizer: "Review Synthesizer",
      agent_started: "Started", agent_completed: "Completed", agent_failed: "Failed",
      agent_reused: "Reused on resume", iteration: "Iteration {number}",
      drafting: "Drafting", reviewing: "Reviewing", revising: "Revising",
      polishing: "Polishing", final_verification: "Final verification", evaluating: "Evaluating",
      evidenceReview: "Claim evidence review", claim: "Claim", citation: "Citation", page: "Page", pages: "Pages",
      evidenceTab: "Evidence Review", backToClaims: "Back to claims", sourceSentence: "Source sentence",
      verificationMode: "Claim verification mode", verificationMode_deterministic: "Deterministic",
      verificationMode_hybrid: "Hybrid", verificationMode_hybrid_adjudication: "Hybrid with adjudication",
      verificationDisclosure: "Deterministic verification checks evidence locally. Both hybrid modes send claims and full-text excerpts to the configured model provider and require credentials.",
      verification_uncertain: "Uncertain", verification_unverified: "Not verified",
      allClaims: "All claims", needsReview: "Needs review", noMatches: "No claims match this filter.",
      conflicts: "Conflicts", coverage: "Coverage", parsedDocuments: "Parsed PDFs", reviewed: "Reviewed",
      clause: "Clause {number}", deterministic: "Deterministic", semantic: "Semantic", adjudication: "Adjudication",
      exactQuote: "Exact quote", passage: "Evidence passage", crossStudy: "Cross-study conflict",
      conflict_direction: "Different directions", conflict_value: "Different values",
      conflictWarning: "Potential disagreement. Compare datasets, models, metrics and experimental conditions.",
      requestSearch: "Request search", acknowledgeConflict: "Acknowledge conflict",
      replaceSearch: "To replace the saved search request, enter a reason and select Require revision.",
      searchUnavailable: "Supplemental search unavailable: {reason}.",
      revisionLimit: "This run has used both evidence revisions.",
      revisionRecovery: "Refresh the source documents or start a new run.",
      evidenceChanged: "Evidence changed. Review the updated passages before deciding.",
      evidenceStale: "Refresh failed. Decisions are paused until the latest evidence loads.",
      resumeEvidence: "All decisions saved. Select Resume to continue.",
      claim_factual: "Factual", claim_synthesis: "Synthesis", claim_opinion: "Opinion",
      claim_transition: "Transition", claim_scope: "Scope",
      claimEvidence: "Claim evidence", noEvidenceClaims: "No claim evidence is available yet.",
      evidenceSummary: "Documents: {documents} · Claims: {claims} · Blocking: {blocking}",
      verification_supported: "Supported", verification_partially_supported: "Partially supported",
      verification_contradicted: "Contradicted", verification_not_found: "Not found",
      verification_full_text_unavailable: "Full text unavailable",
      verification_missing_citation: "Missing citation", noCitation: "No citation",
      requireRevision: "Require revision", acceptRisk: "Accept unavailable-text risk",
      pdfPath: "Local PDF path", importPdf: "Import and index PDF", exportReady: "Audit ZIP created locally.",
      evidenceDecisionSaved: "Evidence decision saved.", pdfImported: "PDF imported and indexed.",
      evidenceDecisionSuperseded: "A previous decision is retained in history but no longer applies because the evidence changed.",
      pending: "Pending", recommended: "Recommended", approved: "Approved", all: "All sources",
      rejected: "Rejected", deferred: "Deferred", include: "Include", review: "Review", exclude: "Exclude",
      waiting: "Waiting", active: "Active", paused: "Paused", retry_wait: "Retry wait",
      running: "Running", succeeded: "Succeeded", partial: "Partial",
      failed: "Failed", cancelled: "Cancelled", completed: "Completed",
      waitingApproval: "Waiting for approval", candidatesCount: "{count} candidates",
      deduplicatedCount: "{count} deduplicated candidates", runMeta: "{id} · {stage} · corpus v{version}",
      workflowProgress: "Workflow progress: stage {current} of 6", unknown: "Unknown",
      noAbstract: "No abstract available.", noIdentifiers: "No identifiers or source URLs available.",
      jobQueued: "Job queued.", jobRunning: "Job running.", jobSucceeded: "Job completed.",
      jobInterrupted: "A previous Job was interrupted when the Workbench backend stopped. Review the run and use Resume when appropriate.",
      mutationSucceeded: "Update saved.", runCancelled: "Run cancelled.",
      discoveryClosed: "Discovery closed.", eventsEmpty: "No events recorded.",
      loadingEvents: "Loading events...", reasonRequired: "A decision reason is required.",
      approvalFieldsRequired: "Category and contribution are required for approval.",
      tagsRequired: "Enter at least one tag before approval.",
      providerRequired: "Select at least one provider when discovery is enabled.",
      loadFailed: "Could not load the workbench.", requestFailed: "The request failed.",
      forbidden: "Mutation access was denied.", invalid_request: "Check the submitted fields.",
      invalid_json: "The server returned invalid data.", not_found: "The requested item was not found.",
      pending_candidates: "Review all pending candidates in Literature before resuming or closing discovery.",
      approval_not_allowed: "Candidate decisions are only allowed while the run is waiting for corpus approval.",
      duplicate_resume_job: "A resume job is already active for this run.",
      run_busy: "This run is still executing. Wait for it to stop before deleting it.",
      run_deletion_busy: "This run is being deleted. Reload the run list and try again.",
      run_not_deletable: "This run can only be deleted after it is cancelled, completed, or failed.",
      run_deletion_conflict: "The run changed status during deletion. Review its current status and try again.",
      runDeleted: "Run deleted permanently.",
      deleteCleanupPending: "Run deleted, but artifact cleanup is still pending.",
      internal_error: "The server could not complete the request.",
      network_error: "The server could not be reached.", jobFailed: "The workflow job failed."
    },
    "zh-CN": {
      brand: "文献综述工作台", workbenchActions: "工作台操作",
      events: "事件记录", previewSurvey: "预览综述", downloadSurvey: "下载 Markdown",
      exportRun: "导出审计 ZIP", resumeRun: "继续运行", closeDiscovery: "关闭检索",
      cancelRun: "取消运行", deleteRun: "删除运行", newRun: "新建文献检索",
      researchRuns: "研究任务",
      runViews: "任务视图", literature: "文献", researchProgress: "研究进度", results: "研究结果",
      noPlan: "此任务没有可查看的研究计划。", noProgress: "暂无研究进度记录。",
      survey: "综述", noSurvey: "暂无可查看的综述。",
      researchMode: "补充研究", researchBudget: "补充研究预算",
      mode_off: "关闭", mode_manual: "手动：每轮检索前询问", mode_auto: "自动：仅预先授权检索",
      max_rounds: "最多轮数", max_queries: "每轮最多检索式", max_results: "每条最多结果",
      max_revisions: "最多修订次数", timeout_minutes: "超时（分钟）", max_cost_usd: "费用上限（美元）",
      noCap: "不设上限", costHint: "费用上限仅适用于补充轮次。设置上限后，若 API 定价或用量未知，将不再启动下一轮。",
      invalidCost: "请输入大于零的美元金额，或留空不设上限。",
      awaiting_research_approval: "补充检索审批", supplemental_discovery: "补充检索",
      awaiting_corpus_approval: "语料审批", awaiting_evidence_review: "证据审查",
      created: "已创建", planning: "规划中", discovering: "检索中",
      acquiring_documents: "获取 PDF", indexing_evidence: "建立证据索引", claim_verification: "核验论断",
      executor_human_research_approval: "补充检索审批", executor_supplemental_discovery: "补充检索",
      researchApproval: "审批补充检索计划 · 第 {number} 轮", approveResearch: "批准检索",
      declineResearch: "拒绝检索", decisionHint: "保存决定后不会自动运行。",
      researchApproved: "已批准补充检索。点击“继续运行”执行检索。",
      researchDeclined: "已拒绝补充检索。点击“继续运行”跳过检索。",
      researchConflict: "你的决定未生效。已保存的决定：{status}。请刷新页面并核对“研究进度”后再继续运行。",
      researchUnknown: "无法确认此计划的审批结果。请刷新页面并核对“研究进度”后再继续运行。",
      reviewSupplement: "请先审批补充检索的候选文献。当前不可重新检索。",
      researchChanged: "计划已变更，请核对当前检索计划后再做决定。",
      researchUnconfirmed: "计划仍待审批，请核对详情后再做决定。",
      research_approval_required: "请先批准或拒绝补充检索计划，再继续运行。",
      rounds: "补充轮次", roundNumber: "第 {number} 轮", noRounds: "暂无补充轮次。",
      roundCounts: "新增候选 {candidates} 篇 · 新增论文 {papers} 篇",
      gaps: "目标缺口", resolvedGaps: "已解决的缺口", currentGaps: "待解决的缺口", noGaps: "暂无待解决的缺口。",
      gap_evidence: "证据", gap_writing: "写作", gap_full_text: "全文", gap_conflict: "冲突",
      declined: "已拒绝", searching: "检索中", screening: "筛选中", stopped: "已停止",
      stopReason: "停止原因", stop_declined: "已拒绝检索", stop_no_new_evidence: "没有新证据",
      stop_gaps_resolved: "缺口已解决", stop_no_new_queries: "没有新检索式",
      stop_provider_failure: "检索平台故障", stop_round_limit: "已达轮次上限",
      stop_no_improvement: "未见改进", stop_timeout: "已达时间上限",
      stop_cost_limit: "已达费用上限", stop_cost_unknown: "已设上限，API 费用未知",
      usage: "任务用量", agentUsage: "各 Agent 用量", active_ms: "运行时间", waiting_ms: "等待时间",
      calls: "调用", retries: "重试", failures: "失败", reused: "复用", duration_ms: "耗时",
      input_tokens: "输入词元", output_tokens: "输出词元", cost_usd: "费用（美元）",
      localStorage: "本地存储", database: "数据库", artifacts: "产物目录",
      liveUpdates: "实时更新", streamConnected: "已连接", streamReconnecting: "正在重连",
      runtimeBackend: "后端", runtimeModel: "模型",
      runtimeExecutor: "当前执行者", runtimeError: "最近安全错误",
      backend_deterministic: "确定性", backend_api: "API",
      model_deterministic: "本地规则", model_multiple_models: "多个模型",
      model_api_configured: "已配置 API", error_none: "无",
      executor_workflow_planner: "工作流规划",
      executor_literature_discovery: "文献检索",
      executor_screening_agent: "筛选 Agent",
      executor_human_approval: "人工审批",
      executor_document_acquisition: "PDF 获取",
      executor_evidence_indexing: "证据索引",
      executor_claim_verification: "论断核验",
      executor_human_evidence_review: "人工证据审查",
      executor_evaluation_reflection: "评估与反思",
      executor_model_agent_loop: "模型 Agent 回环",
      executor_deterministic_agent_loop: "确定性 Agent 回环",
      executor_workflow_engine: "工作流引擎", executor_completed: "已完成",
      retryable_api_failure: "可重试 API 失败",
      permanent_api_failure: "永久 API 失败",
      retryable_workflow_failure: "可重试工作流失败",
      workflow_failure: "工作流失败",
      loadingRuns: "正在加载研究任务...", loadingDetail: "正在加载运行详情...",
      noRuns: "暂无研究任务。", createFirstRun: "创建首个任务",
      retry: "重试", candidates: "候选论文", candidateFilters: "候选论文筛选",
      candidateTable: "检索到的候选文献", paper: "论文", year: "年份",
      source: "来源", score: "评分", status: "状态", noCandidates: "当前筛选条件下没有候选论文。",
      discoveryEmptyTitle: "检索已完成，但没有需要审批的候选论文。",
      discoveryEmptyHint: "当前没有可审批论文。请先查看上方检索摘要，再选择重新检索或用种子语料继续。",
      discoverySummaryTitle: "检索摘要", discoveryReview: "检索需要确认",
      retryDiscovery: "重新检索", retryDiscoveryHint: "在当前研究任务中运行新一轮检索；已有候选论文和审批决定都会保留。",
      runDiscoveryAttempt: "运行本轮检索", discoveryRetryQueued: "重新检索任务已进入队列。",
      customQueries: "自定义检索式", customQueriesPlaceholder: "每行填写一条精确的学术检索式",
      customQueriesHint: "可选。每行一条精确检索式；留空时自动生成四条检索式。",
      retryQueryHint: "可以修改系统建议，也可以每行填写一条精确检索式。",
      queryRequired: "最多填写八条检索式，每行一条。",
      funnelRaw: "原始结果", funnelNormalized: "标准化", funnelDeduplicated: "去重后",
      funnelScreened: "筛选后", funnelNew: "新增候选", discoveryAttempts: "检索轮次",
      attemptSummary: "第 {number} 轮 · {status} · {providers}",
      continueSeedCorpus: "使用种子语料继续",
      empty_corpus: "没有种子论文或已批准的论文。请重新检索并至少批准一篇论文。",
      discoveryIssue_empty_corpus: "尚无已批准的论文",
      discoveryMessage_empty_corpus: "此任务没有种子论文，也没有已批准的候选论文。",
      recommendation_approve_or_retry: "请至少批准一篇论文，并处理全部待审批论文。若没有待审批论文，请重新检索。",
      discoveryIssue_ok: "检索可用",
      discoveryIssue_not_run: "未运行检索",
      discoveryIssue_running: "正在检索",
      discoveryIssue_zero_candidates: "没有可审批候选",
      discoveryIssue_partial_provider_failure: "检索平台警告",
      discoveryIssue_provider_failure: "检索平台失败",
      discoveryMessage_ok: "自动检索找到了候选论文，可以进入人工筛选。",
      discoveryMessage_not_run: "此任务没有启用自动文献检索。",
      discoveryMessage_running: "自动检索仍在运行。任务完成前，检索结果和候选数量都可能继续变化。",
      discoveryMessage_zero_candidates: "自动检索已经运行，但没有文献通过去重和筛选。工作流已暂停，方便你先确认原因再生成综述。",
      discoveryMessage_zero_candidates_completed: "自动检索已经运行，但没有文献通过去重和筛选。这个旧任务已经完成；新的 0 候选任务会在生成综述前暂停等待确认。",
      discoveryMessage_partial_provider_failure: "检索找到了候选论文，但至少一个平台失败或被限流。继续前建议查看平台细节。",
      discoveryMessage_provider_failure: "所选平台没有返回可用结果。请调整平台或检索式，然后在当前任务中重新检索。",
      providerSummary: "{provider}：{queries} 次查询，{results} 条结果，{failures} 次失败",
      providerError_rate_limited: "最近错误：请求被限流。可以配置 API key 或稍后重试。",
      providerError_network_unavailable: "最近错误：网络不可用。可以稍后重试。",
      providerError_timeout: "最近错误：请求超时。可以稍后重试。",
      providerError_provider_error: "最近错误：检索平台请求失败。",
      providerErrors: "出现过的错误：{errors}",
      providerErrorLabel_rate_limited: "请求限流",
      providerErrorLabel_network_unavailable: "网络不可用",
      providerErrorLabel_timeout: "请求超时",
      providerErrorLabel_provider_error: "平台请求失败",
      recommendation_broaden_topic: "调整为更学术的查询词，或适当放宽主题表述。",
      recommendation_increase_max_results: "调高每条查询的最大结果数。",
      recommendation_try_arxiv_only: "如果 Semantic Scholar 被限流，可以先只用 arXiv。",
      recommendation_review_seed_corpus: "检查种子语料；它可能和当前研究主题不匹配。",
      recommendation_configure_semantic_scholar_key: "配置 SEMANTIC_SCHOLAR_API_KEY，提高 Semantic Scholar 配额。",
      recommendation_retry_discovery_later: "等待平台或网络恢复后重新检索。",
      recommendation_continue_with_seed_corpus: "只有在确认当前种子语料适合主题时，才继续生成综述。",
      selectCandidate: "请选择候选论文", selectCandidateHint: "此处显示论文元数据与审批操作。",
      detailLoadFailed: "无法加载运行详情",
      abstractEvidence: "摘要证据", screeningRecommendation: "筛选建议",
      identifiers: "标识符与来源", approvalMetadata: "审批信息",
      category: "研究类别", contribution: "核心贡献", tags: "标签",
      decisionReason: "审批理由", approve: "批准", defer: "暂缓", reject: "拒绝",
      equivalentCli: "等价 CLI 命令：", close: "关闭", topic: "研究主题", runId: "运行 ID",
      corpusPath: "语料路径", deletePermanently: "永久删除",
      deleteRunScope: "SQLite 历史记录和运行产物将被删除。",
      deleteRunUnaffected: "种子语料库和共享检索平台缓存不受影响。",
      enableDiscovery: "检索更多文献", providers: "检索平台",
      enableFullText: "下载 PDF，并按全文证据核验论断",
      enableOcr: "对扫描页使用 OCR 文字识别", ocrLanguage: "OCR 识别语言",
      ocrEnglish: "英语", ocrChinese: "简体中文", ocrBoth: "英语 + 简体中文",
      textOnly: "仅看文本", pdfViewer: "PDF 原页", pdfSource: "来源片段",
      openPdf: "在 PDF 中查看", pageNumber: "页码", previousPage: "上一页", nextPage: "下一页",
      zoomIn: "放大", zoomOut: "缩小", fitWidth: "适应宽度", retryPage: "重新加载此页",
      pageLoading: "正在加载第 {number} 页…", pageFailed: "无法显示此页。",
      pageAlt: "{citation}，第 {number} 页", pdfQuality: "质量：{value}",
      pdf_native: "原生文本", pdf_ocr: "OCR 识别", pdf_unavailable: "文本不可用",
      pagePrecise: "已高亮证据片段", pageImprecise: "此页无法精确定位，未显示高亮。",
      evidenceGrade: "等级 {grade}", grade_A: "原生文本", grade_B: "已采纳的 OCR 文本",
      grade_C: "摘要", grade_D: "元数据", grade_E: "不可用", noGrade: "未评级",
      maxResults: "每条查询的最大结果数", startRun: "开始运行",
      reviewProfile: "综述模式", profile_memory: "记忆研究", profile_general: "通用", profile_custom: "自定义",
      discoveryOnly: "可选。留空时仅使用本次检索发现的论文。",
      corpusRequired: "关闭检索后必须填写语料路径。",
      previewPlan: "预览计划", generatingPlan: "正在生成计划...", discardPlan: "放弃计划",
      researchPlan: "研究计划", planApproval: "我已审核并批准此研究计划。",
      planHint: "每行填写一项，所有字段均为必填项。",
      planTopic: "请填写 1 至 250 个字符的研究主题。",
      planRequired: "开始运行前，请预览并批准研究计划。",
      planInvalid: "请检查研究计划和运行设置后重试。",
      planEmpty: "每个字段至少填写一项。",
      planQueries: "最多填写 8 条检索式，每条不超过 300 个字符。",
      planSections: "请填写 3 至 16 个不重复的标题，每个不超过 120 个字符且不含 #。首项为 Abstract，末项为 References。",
      fixedSections: "记忆研究模式使用固定大纲。",
      questions: "研究问题", keywords: "关键词", queries: "检索式",
      inclusion_criteria: "纳入标准", exclusion_criteria: "排除标准",
      sections: "章节标题", rubric: "评价标准",
      agentTimeline: "Agent 时间线", noAgentEvents: "暂无 Agent 活动",
      reportInputs: "输入报告", citation_audit: "引用审计", domain_review: "领域评审",
      structure_review: "结构评审", review_synthesizer: "评审综合器",
      agent_started: "已开始", agent_completed: "已完成", agent_failed: "失败",
      agent_reused: "继续运行时复用了已有结果", iteration: "第 {number} 轮",
      drafting: "起草", reviewing: "审阅", revising: "修订",
      polishing: "润色", final_verification: "最终核验", evaluating: "评估",
      evidenceReview: "论断证据审查", claim: "论断", citation: "引用", page: "页码", pages: "页码",
      evidenceTab: "证据审查", backToClaims: "返回论断列表", sourceSentence: "原始句子",
      verificationMode: "论断核验模式", verificationMode_deterministic: "确定性核验",
      verificationMode_hybrid: "混合核验", verificationMode_hybrid_adjudication: "混合核验与裁决",
      verificationDisclosure: "确定性核验在本地检查证据。两种混合模式都会将论断和全文片段发送给已配置的模型服务商，需要提供访问凭据。",
      verification_uncertain: "不确定", verification_unverified: "尚未核验",
      allClaims: "全部论断", needsReview: "待审查", noMatches: "没有符合筛选条件的论断。",
      conflicts: "冲突", coverage: "支持覆盖率", parsedDocuments: "已解析 PDF", reviewed: "已审查",
      clause: "第 {number} 个分句", deterministic: "确定性核验", semantic: "语义核验", adjudication: "裁决",
      exactQuote: "原文引句", passage: "证据片段", crossStudy: "跨研究冲突",
      conflict_direction: "变化方向不同", conflict_value: "数值不同",
      conflictWarning: "研究结果可能存在分歧。请比较数据集、模型、指标和实验条件。",
      requestSearch: "请求补充检索", acknowledgeConflict: "确认冲突",
      replaceSearch: "如需替换已保存的检索请求，请填写原因并选择“要求修订”。",
      searchUnavailable: "无法补充检索：{reason}。",
      revisionLimit: "本次运行已用完两次证据修订机会。",
      revisionRecovery: "请更新来源文档或开始新运行。",
      evidenceChanged: "证据已变化。请重新审查最新片段后再做决定。",
      evidenceStale: "刷新失败。获取最新证据前暂时无法提交决定。",
      resumeEvidence: "所有决定均已保存，请点击“继续运行”。",
      claim_factual: "事实", claim_synthesis: "综合", claim_opinion: "观点",
      claim_transition: "过渡", claim_scope: "范围",
      claimEvidence: "论断证据", noEvidenceClaims: "尚无可审查的论断证据。",
      evidenceSummary: "{documents} 份文档 · {claims} 条论断 · {blocking} 条阻塞",
      verification_supported: "已支持", verification_partially_supported: "部分支持",
      verification_contradicted: "相互矛盾", verification_not_found: "未找到支持证据",
      verification_full_text_unavailable: "全文不可得",
      verification_missing_citation: "缺少引用", noCitation: "无引用",
      requireRevision: "要求修订", acceptRisk: "接受全文不可得风险",
      pdfPath: "本地 PDF 路径", importPdf: "导入并索引 PDF", exportReady: "审计 ZIP 已生成到本地。",
      evidenceDecisionSaved: "证据决定已保存。", pdfImported: "PDF 已导入并完成索引。",
      evidenceDecisionSuperseded: "历史决定仍保留在审计记录中，但因证据已变化，不再适用于当前结果。",
      pending: "待处理", recommended: "推荐", approved: "已批准", all: "全部来源",
      rejected: "已拒绝", deferred: "暂缓", include: "纳入", review: "复核", exclude: "排除",
      waiting: "等待中", active: "运行中", paused: "已暂停", retry_wait: "等待重试",
      running: "运行中", succeeded: "成功", partial: "部分成功",
      failed: "失败", cancelled: "已取消", completed: "已完成",
      waitingApproval: "等待人工审批", candidatesCount: "{count} 篇候选论文",
      deduplicatedCount: "{count} 篇去重候选论文", runMeta: "{id} · {stage} · 语料版本 {version}",
      workflowProgress: "工作流进度：第 {current} 阶段，共 6 阶段", unknown: "未知",
      noAbstract: "暂无摘要。", noIdentifiers: "暂无标识符或来源链接。",
      jobQueued: "任务已进入队列。", jobRunning: "任务正在运行。", jobSucceeded: "任务已完成。",
      jobInterrupted: "工作台后端停止时有任务尚未完成，现已标记为中断。请检查对应运行，并在合适时点击继续运行。",
      mutationSucceeded: "更新已保存。", runCancelled: "运行已取消。",
      discoveryClosed: "检索已关闭。", eventsEmpty: "暂无事件记录。",
      loadingEvents: "正在加载事件...", reasonRequired: "请填写审批理由。",
      approvalFieldsRequired: "批准论文时必须填写研究类别与核心贡献。",
      tagsRequired: "批准论文前请至少填写一个标签。",
      providerRequired: "启用检索时，请至少选择一个平台。",
      loadFailed: "无法加载工作台。", requestFailed: "请求失败。",
      forbidden: "没有修改权限。", invalid_request: "请检查提交字段。",
      invalid_json: "服务器返回了无效数据。", not_found: "找不到所请求的项目。",
      pending_candidates: "继续运行或关闭检索前，请在“文献”中处理全部待审批论文。",
      approval_not_allowed: "仅可在任务等待语料审批时处理候选论文。",
      duplicate_resume_job: "此运行已有继续任务正在执行。",
      run_busy: "此运行仍在执行。请等待执行停止后再删除。",
      run_deletion_busy: "此运行正在删除。请刷新运行列表后重试。",
      run_not_deletable: "仅可删除已取消、已完成或失败的运行。",
      run_deletion_conflict: "删除期间运行状态发生变化，请检查当前状态后重试。",
      runDeleted: "运行已永久删除。",
      deleteCleanupPending: "运行已删除，但产物清理仍在等待完成。",
      internal_error: "服务器无法完成请求。", network_error: "无法连接服务器。",
      jobFailed: "工作流任务失败。"
    }
  };

  const config = readConfig();
  const planFields = [
    "questions", "keywords", "queries", "inclusion_criteria", "exclusion_criteria", "sections", "rubric"
  ];
  const apiPaths = Object.freeze({
    plan: "/api/plan",
    runs: "/api/runs",
    jobs: "/api/jobs/",
    events: "/events",
    candidates: "/candidates",
    approve: "/approve",
    defer: "/defer",
    reject: "/reject",
    resume: "/resume",
    cancel: "/cancel",
    closeDiscovery: "/close-discovery",
    researchDecision: "/research-decision",
    retryDiscovery: "/retry-discovery"
  });
  const runStatuses = Object.freeze([
    "waiting", "active", "paused", "retry_wait", "failed", "cancelled", "completed"
  ]);
  const selectedRunQueryParam = "run";
  const selectedRunStorageKey = "literature-review-selected-run-id";
  const acknowledgedInterruptedJobStorageKey = "literature-review-interrupted-job-id";
  const state = {
    language: storedLanguage() || browserLanguage(),
    runs: [],
    detail: null,
    view: "literature",
    planPreview: null,
    planRequest: null,
    candidates: [],
    selectedRunId: storedSelectedRunId(),
    submittedResearch: null,
    selectedCandidateId: null,
    selectedClaimId: null,
    evidenceFilter: "all",
    evidenceChanged: false,
    pdf: null,
    importingPdf: false,
    filter: "pending",
    detailState: "empty",
    detailError: "",
    candidateRefreshError: "",
    runGeneration: 0,
    candidateGeneration: 0,
    activeRunRequests: new Set(),
    activeCandidateRequests: new Set(),
    pending: false,
    stopped: false,
    jobIds: new Set(),
    startJobs: new Map(),
    manualSelectionVersion: 0,
    jobTimer: null,
    runTimer: null,
    loadingRuns: false,
    pollingJobs: false,
    deletingRun: false,
    deleteTarget: null,
    suppressDeleteFocusRestore: false,
    stableFeedback: null,
    runReloadPromise: null,
    queuedRunReload: null,
    runReloadGeneration: 0,
    eventStream: null,
    streamConnected: false,
    streamRefreshTimer: null
  };

  const terminalRunStatuses = new Set(runStatuses.slice(4));
  const deletableRunStatuses = new Set(["cancelled", "completed", "failed"]);
  const pollableRunStatuses = new Set(["waiting", "active", "retry_wait"]);
  const terminalJobStatuses = new Set(["succeeded", "failed", "interrupted"]);
  const stageGroups = [
    ["created", "planning"],
    ["discovering", "screening"],
    ["awaiting_corpus_approval", "acquiring_documents", "indexing_evidence"],
    ["drafting", "reviewing", "revising", "polishing", "final_verification",
      "awaiting_research_approval", "supplemental_discovery"],
    ["claim_verification", "awaiting_evidence_review", "evaluating"],
    ["completed"]
  ];

  function byId(id) {
    return document.getElementById(id);
  }

  function readConfig() {
    try {
      return JSON.parse(byId("workbench-config").textContent);
    } catch (_) {
      return {
        mutationToken: "",
        defaultCorpusPath: null,
        databasePath: "",
        artifactRoot: "",
        providers: []
      };
    }
  }

  function storedLanguage() {
    try {
      const value = localStorage.getItem("literature-review-language");
      return messages[value] ? value : null;
    } catch (_) {
      return null;
    }
  }

  function urlSelectedRunId() {
    try {
      return new URL(window.location.href).searchParams.get(selectedRunQueryParam) || null;
    } catch (_) {
      return null;
    }
  }

  function storedSelectedRunId() {
    const fromUrl = urlSelectedRunId();
    if (fromUrl) return fromUrl;
    try {
      return localStorage.getItem(selectedRunStorageKey) || null;
    } catch (_) {
      return null;
    }
  }

  function updateSelectedRunUrl(runId) {
    try {
      const url = new URL(window.location.href);
      if (runId) url.searchParams.set(selectedRunQueryParam, runId);
      else url.searchParams.delete(selectedRunQueryParam);
      window.history.replaceState(null, "", `${url.pathname}${url.search}${url.hash}`);
    } catch (_) {}
  }

  function storeSelectedRunId(runId) {
    try {
      if (runId) localStorage.setItem(selectedRunStorageKey, runId);
      else localStorage.removeItem(selectedRunStorageKey);
    } catch (_) {}
    updateSelectedRunUrl(runId);
  }

  function runHref(runId) {
    try {
      const url = new URL(window.location.href);
      url.searchParams.set(selectedRunQueryParam, runId);
      return `${url.pathname}${url.search}${url.hash}`;
    } catch (_) {
      return `?${selectedRunQueryParam}=${encodeURIComponent(runId)}`;
    }
  }

  function browserLanguage() {
    const languages = navigator.languages && navigator.languages.length
      ? navigator.languages
      : [navigator.language];
    return languages.some((language) => String(language).toLowerCase().startsWith("zh"))
      ? "zh-CN"
      : "en";
  }

  function renderProviderOptions() {
    const providers = Array.isArray(config.providers) ? config.providers : [];
    [
      ["provider-options", "providers", "provider"],
      ["retry-provider-options", "retry-providers", "retry-provider"]
    ].forEach(([containerId, name, prefix]) => {
      const container = byId(containerId);
      container.replaceChildren();
      providers.forEach((provider) => {
        if (!provider || !provider.id) return;
        const label = document.createElement("label");
        label.className = "check-row";
        const input = document.createElement("input");
        input.type = "checkbox";
        input.name = name;
        input.value = provider.id;
        input.defaultChecked = provider.default_enabled !== false;
        input.id = `${prefix}-${provider.id.replaceAll("_", "-")}`;
        const text = document.createElement("span");
        text.textContent = provider.label || provider.id;
        label.htmlFor = input.id;
        label.append(input, text);
        container.append(label);
      });
    });
  }

  function t(key, values = {}) {
    let text = Object.hasOwn(messages[state.language], key) ? messages[state.language][key]
      : Object.hasOwn(messages.en, key) ? messages.en[key] : String(key ?? "");
    Object.entries(values).forEach(([name, value]) => {
      text = text.replaceAll(`{${name}}`, () => String(value));
    });
    return text;
  }

  function applyLanguage(language) {
    state.language = messages[language] ? language : "en";
    document.documentElement.lang = state.language;
    document.querySelectorAll("[data-i18n]").forEach((element) => {
      element.textContent = t(element.dataset.i18n);
    });
    document.querySelectorAll("[data-i18n-aria]").forEach((element) => {
      element.setAttribute("aria-label", t(element.dataset.i18nAria));
      if (element.closest(".pdf-toolbar")) element.title = t(element.dataset.i18nAria);
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((element) => {
      element.setAttribute("placeholder", t(element.dataset.i18nPlaceholder));
    });
    const toggle = byId("language-toggle");
    toggle.setAttribute("aria-label", state.language === "zh-CN" ? "Switch interface to English" : "切换界面为中文");
    renderStreamState();
    renderAll();
  }

  function renderStreamState() {
    const element = byId("stream-state");
    if (!element) return;
    element.textContent = t(state.streamConnected ? "streamConnected" : "streamReconnecting");
    element.dataset.connected = String(state.streamConnected);
  }

  function scheduleStreamRefresh(event) {
    if (!event || state.stopped) return;
    if (event.event_type === "job.updated") {
      const payload = event.payload || {};
      if (payload.job_id && ["queued", "running"].includes(payload.status)) {
        state.jobIds.add(payload.job_id);
      }
      if (payload.job_id && state.jobIds.has(payload.job_id)) scheduleJobPoll(0);
    }
    clearTimeout(state.streamRefreshTimer);
    state.streamRefreshTimer = setTimeout(async () => {
      await loadRuns({ preserveSelection: true, force: true });
    }, 120);
  }

  function connectEventStream() {
    if (state.eventStream) return;
    if (state.stopped || typeof window.EventSource !== "function") {
      renderStreamState();
      return;
    }
    const stream = new EventSource("/api/stream");
    state.eventStream = stream;
    stream.addEventListener("open", () => {
      if (state.eventStream !== stream) return;
      state.streamConnected = true;
      renderStreamState();
    });
    stream.addEventListener("change", (message) => {
      if (state.eventStream !== stream) return;
      try {
        scheduleStreamRefresh(JSON.parse(message.data));
      } catch (_) {}
    });
    stream.addEventListener("error", () => {
      if (state.eventStream !== stream) return;
      state.streamConnected = false;
      renderStreamState();
    });
  }

  class APIError extends Error {
    constructor(code, message, fields = {}) {
      super(message);
      this.name = "APIError";
      this.code = code;
      this.fields = fields;
    }
  }

  async function api(path, options = {}) {
    const method = options.method || "GET";
    const headers = { "Accept": "application/json" };
    if (method !== "GET") {
      headers["Content-Type"] = "application/json";
      headers["X-Workbench-Token"] = config.mutationToken;
    }
    let response;
    try {
      response = await fetch(path, {
        method,
        headers,
        signal: options.signal,
        cache: options.cache,
        body: options.body === undefined ? undefined : JSON.stringify(options.body),
        credentials: "same-origin"
      });
    } catch (_) {
      throw new APIError("network_error", "Network request failed.");
    }
    let payload;
    try {
      payload = await response.json();
    } catch (_) {
      throw new APIError("invalid_json", "Response was not valid JSON.");
    }
    if (!response.ok) {
      const error = payload && payload.error ? payload.error : {};
      throw new APIError(error.code || "request_failed", error.message || "Request failed.", error);
    }
    return payload;
  }

  function safeDate(value) {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? String(value || "") : date.toLocaleString(state.language);
  }

  function shortId(value) {
    const id = String(value || "");
    return id.length > 19 ? `${id.slice(0, 11)}…${id.slice(-6)}` : id;
  }

  function showFeedback(message, isError = false, options = {}) {
    if (options.background && state.stableFeedback && !isError) return;
    if (!options.background || isError) {
      state.stableFeedback = options.persistent && message
        ? { message, isError, warning: Boolean(options.warning) }
        : null;
    }
    const element = byId("feedback");
    element.textContent = message;
    element.classList.toggle("error", isError);
    element.classList.toggle("warning", Boolean(options.warning));
    element.hidden = !message;
  }

  function errorMessage(error) {
    if (error instanceof APIError) {
      const base = t(error.code);
      if (error.code === "pending_candidates" && error.fields.pending_count !== undefined) {
        return `${base} (${error.fields.pending_count})`;
      }
      return base;
    }
    return t("requestFailed");
  }

  function setInitialState(name, message = "") {
    byId("app-loading").hidden = name !== "loading";
    byId("app-empty").hidden = name !== "empty";
    byId("app-error").hidden = name !== "error";
    byId("workbench-shell").hidden = name !== "ready";
    if (name === "error") byId("app-error-message").textContent = message;
  }

  function resetCandidateForm() {
    state.candidateRefreshError = "";
    byId("candidate-category").value = "";
    byId("candidate-contribution").value = "";
    byId("candidate-tags").value = "";
    byId("candidate-reason").value = "";
  }

  function preserveDraftOnError(error, detailFailed = true) {
    if (!selectedCandidate() && !selectedClaim() && !state.detail?.research_progress) return false;
    state.candidateRefreshError = errorMessage(error);
    if (detailFailed) state.detailError = state.candidateRefreshError;
    showFeedback(state.candidateRefreshError, true);
    renderCandidateDetail();
    updateActions();
    scheduleRunPoll();
    return true;
  }

  function beginRunSelection(runId) {
    state.runGeneration += 1;
    state.candidateGeneration += 1;
    state.selectedRunId = runId;
    state.submittedResearch = null;
    state.view = "literature";
    state.evidenceFilter = "all";
    storeSelectedRunId(runId);
    state.selectedCandidateId = null;
    state.selectedClaimId = null;
    resetClaimForm();
    state.detail = null;
    state.candidates = [];
    state.detailState = runId ? "loading" : "empty";
    state.detailError = "";
    clearTimeout(state.runTimer);
    resetCandidateForm();
    renderAll();
    return state.runGeneration;
  }

  function isCurrentRunRequest(runId, generation) {
    return state.selectedRunId === runId && state.runGeneration === generation;
  }

  function isCurrentCandidateRequest(runId, filter, runGeneration, candidateGeneration) {
    return isCurrentRunRequest(runId, runGeneration)
      && state.filter === filter
      && state.candidateGeneration === candidateGeneration;
  }

  async function refreshRunDetail(runId) {
    if (state.selectedRunId !== runId) return;
    state.runGeneration += 1;
    state.candidateGeneration += 1;
    await loadRunDetail(runId, state.runGeneration);
  }

  function candidateRequestPath(runId, filter) {
    const base = `${apiPaths.runs}/${encodeURIComponent(runId)}${apiPaths.candidates}`;
    if (filter === "pending" || filter === "approved") {
      return `${base}?status=${encodeURIComponent(filter)}`;
    }
    return base;
  }

  async function performRunLoad({ preserveSelection, fallbackToFirst, generation }) {
    state.loadingRuns = true;
    if (!state.runs.length && generation === state.runReloadGeneration) {
      setInitialState("loading");
    }
    try {
      const runs = await api("/api/runs");
      if (generation !== state.runReloadGeneration) return;
      state.runs = Array.isArray(runs) ? runs : [];
      const selectedExists = state.runs.some((run) => run.run_id === state.selectedRunId);
      if (!preserveSelection || (!selectedExists && fallbackToFirst)) {
        beginRunSelection(state.runs[0] ? state.runs[0].run_id : null);
      } else if (state.selectedRunId) {
        if (selectedExists) storeSelectedRunId(state.selectedRunId);
        else beginRunSelection(null);
      }
      renderRuns();
      if (!state.selectedRunId) {
        setInitialState("empty");
        renderAll();
        return;
      }
      setInitialState("ready");
      await loadRunDetail(state.selectedRunId, state.runGeneration);
    } catch (error) {
      if (generation === state.runReloadGeneration) {
        if (preserveSelection && preserveDraftOnError(error)) return;
        setInitialState("error", errorMessage(error));
      }
    } finally {
      state.loadingRuns = false;
    }
  }

  async function loadRuns({
    preserveSelection = true,
    force = false,
    fallbackToFirst = false
  } = {}) {
    if (state.stopped) return;
    if (force) {
      state.runReloadGeneration += 1;
    }
    let request = {
      preserveSelection,
      fallbackToFirst,
      generation: state.runReloadGeneration
    };
    if (state.runReloadPromise) {
      if (force) {
        state.queuedRunReload = request;
      }
      return state.runReloadPromise;
    }
    state.runReloadPromise = (async () => {
      while (request && !state.stopped) {
        state.queuedRunReload = null;
        await performRunLoad(request);
        request = state.queuedRunReload;
      }
    })();
    try {
      await state.runReloadPromise;
    } finally {
      state.runReloadPromise = null;
    }
  }

  async function recoverActiveJobs() {
    try {
      const [jobs, history] = await Promise.all([
        api("/api/jobs?status=active"),
        api("/api/jobs")
      ]);
      if (!Array.isArray(jobs)) throw new Error("invalid active job response");
      if (!Array.isArray(history)) throw new Error("invalid job history response");
      const interrupted = history.slice().reverse().find((job) => (
        job && job.job_id && job.status === "interrupted"
      ));
      if (
        interrupted
        && localStorage.getItem(acknowledgedInterruptedJobStorageKey) !== interrupted.job_id
      ) {
        localStorage.setItem(acknowledgedInterruptedJobStorageKey, interrupted.job_id);
        showFeedback(t("jobInterrupted"), true, { background: true });
      }
      jobs.forEach((job) => {
        if (!job || !job.job_id || !["queued", "running"].includes(job.status)) return;
        state.jobIds.add(job.job_id);
        if (job.kind === "start") {
          state.startJobs.set(job.job_id, {
            topic: "",
            submittedAtMs: Date.now(),
            selectionVersion: state.manualSelectionVersion,
            autoSelected: true,
            resultRunId: null
          });
        }
      });
      if (!state.jobIds.size) return;
      const hasRunningJob = jobs.some((job) => job && job.status === "running");
      showFeedback(
        t(hasRunningJob ? "jobRunning" : "jobQueued"),
        false,
        { background: true }
      );
      scheduleJobPoll(0);
    } catch (error) {
      showFeedback(errorMessage(error), true, { background: true });
    }
  }

  async function loadRunDetail(runId, generation = state.runGeneration, { quiet = false } = {}) {
    if (!runId || state.stopped || state.activeRunRequests.has(generation)) return;
    state.activeRunRequests.add(generation);
    try {
      const detail = await api(`/api/runs/${encodeURIComponent(runId)}`);
      if (!isCurrentRunRequest(runId, generation)) return;
      if (detail?.run?.run_id !== runId) throw new APIError("invalid_json", "Unexpected run detail");
      const previous = selectedClaim();
      state.detail = detail;
      if (!hasResearchGate()) state.submittedResearch = null;
      state.detailState = "ready";
      state.detailError = "";
      const current = selectedClaim();
      if (!current) {
        state.selectedClaimId = null;
        resetClaimForm();
      } else if (previous && evidenceIdentity(previous) !== evidenceIdentity(current)) {
        resetClaimForm();
        state.evidenceChanged = true;
      } else if (current.decision?.decision_id !== previous?.decision?.decision_id
          || current.decision?.action !== previous?.decision?.action) {
        byId("evidence-decision-reason").value = "";
      }
      renderAll();
      await loadCandidates(runId, state.filter, generation, { preserveSelection: true });
      scheduleRunPoll();
    } catch (error) {
      if (!isCurrentRunRequest(runId, generation)) return;
      if (preserveDraftOnError(error)) return;
      state.detail = null;
      state.candidates = [];
      state.selectedCandidateId = null;
      state.detailState = "error";
      state.detailError = errorMessage(error);
      resetCandidateForm();
      renderAll();
      if (!quiet) showFeedback(state.detailError, true);
    } finally {
      state.activeRunRequests.delete(generation);
    }
  }

  async function loadCandidates(
    runId,
    filter,
    runGeneration = state.runGeneration,
    { preserveSelection = false } = {}
  ) {
    const candidateGeneration = ++state.candidateGeneration;
    const requestKey = `${runGeneration}:${candidateGeneration}`;
    state.activeCandidateRequests.add(requestKey);
    try {
      let candidates = await api(candidateRequestPath(runId, filter));
      if (!Array.isArray(candidates)) throw new Error("invalid candidate response");
      if (filter === "recommended") {
        candidates = candidates.filter((candidate) => candidate.recommendation === "include");
      }
      if (!isCurrentCandidateRequest(runId, filter, runGeneration, candidateGeneration)) return;
      if (state.candidateRefreshError && byId("feedback").textContent === state.candidateRefreshError) {
        showFeedback("");
      }
      state.candidateRefreshError = "";
      state.candidates = candidates;
      const selectedExists = state.candidates.some(
        (candidate) => candidate.candidate_id === state.selectedCandidateId
      );
      if (!preserveSelection || !selectedExists) {
        state.selectedCandidateId = null;
        resetCandidateForm();
      }
      renderCandidates();
      renderCandidateDetail();
      updateActions();
    } catch (error) {
      if (!isCurrentCandidateRequest(runId, filter, runGeneration, candidateGeneration)) return;
      if (preserveSelection && preserveDraftOnError(error, false)) return;
      state.candidates = [];
      state.selectedCandidateId = null;
      resetCandidateForm();
      renderCandidates();
      renderCandidateDetail();
      showFeedback(errorMessage(error), true);
    } finally {
      state.activeCandidateRequests.delete(requestKey);
    }
  }

  function renderAll() {
    renderRuns();
    renderRunDetail();
    renderResearchPlan();
    renderAgentTimeline();
    renderResearchProgress();
    renderView();
    renderDiscoverySummary();
    renderEvidence();
    renderCandidates();
    renderCandidateDetail();
    updateActions();
    renderDeleteRunDialog();
  }

  function renderView() {
    for (const tab of document.querySelectorAll(".view-tabs [role=tab]")) {
      const active = tab.id === "tab-" + state.view;
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      byId(tab.getAttribute("aria-controls")).hidden = !active;
    }
    const survey = state.detail?.outputs;
    byId("survey-empty").hidden = Boolean(survey?.survey_available);
    const result = byId("survey-result");
    result.hidden = !survey?.survey_available;
    const markdown = result.hidden ? "" : survey.survey_markdown || "";
    if (result.textContent !== markdown) result.textContent = markdown;
    byId("tab-evidence").classList.toggle("attention", evidenceClaims().some(needsReview));
  }

  function selectView(tab) {
    state.view = tab.id.slice(4);
    renderView();
    renderEvidence();
    renderCandidateDetail();
    tab.focus();
  }

  function renderRuns() {
    const list = byId("runs-list");
    list.replaceChildren();
    state.runs.forEach((run) => {
      const link = document.createElement("a");
      link.href = runHref(run.run_id);
      link.className = "run-button";
      link.classList.toggle("selected", run.run_id === state.selectedRunId);
      if (run.run_id === state.selectedRunId) link.setAttribute("aria-current", "page");
      if (state.pending || state.deletingRun) link.setAttribute("aria-disabled", "true");
      const title = document.createElement("strong");
      title.textContent = run.topic;
      const meta = document.createElement("span");
      const count = Object.values(run.candidate_counts || {}).reduce((sum, value) => sum + Number(value || 0), 0);
      meta.textContent = `${runStatusLabel(run)} · ${t("candidatesCount", { count })}`;
      link.append(title, meta);
      link.addEventListener("click", (event) => {
        if (link.getAttribute("aria-disabled") === "true") {
          event.preventDefault();
          return;
        }
        if (
          event.defaultPrevented
          || event.button !== 0
          || event.metaKey
          || event.ctrlKey
          || event.shiftKey
          || event.altKey
        ) return;
        event.preventDefault();
        selectRun(run.run_id);
      });
      list.append(link);
    });
  }

  function runStatusLabel(run) {
    if (run.status === "waiting" && run.current_stage === "awaiting_research_approval") {
      return t("awaiting_research_approval");
    }
    const counts = run.candidate_counts || (
      state.detail && state.detail.run && state.detail.run.run_id === run.run_id
        ? state.detail.candidate_counts || {}
        : {}
    );
    const count = Object.values(counts).reduce((sum, value) => sum + Number(value || 0), 0);
    if (run.current_stage === "awaiting_corpus_approval" && count === 0) return t("discoveryReview");
    if (run.current_stage === "awaiting_corpus_approval") return t("waitingApproval");
    return t(run.status || "unknown");
  }

  function renderRuntime(runtime) {
    runtime = runtime || {};
    const backend = runtime.backend || "deterministic";
    byId("runtime-backend").textContent = t(`backend_${backend}`);
    byId("runtime-model").textContent = runtimeModelLabel(runtime);
    byId("runtime-executor").textContent = t(`executor_${runtime.current_executor || "workflow_engine"}`);
    byId("runtime-error").textContent = runtime.safe_error_category
      ? t(runtime.safe_error_category)
      : t("error_none");
  }

  function runtimeModelLabel(runtime) {
    const names = Array.isArray(runtime.model_names) ? runtime.model_names : [];
    if (runtime.model_summary === "single_model" && names.length) return names[0];
    if (runtime.model_summary === "multiple_models") return t("model_multiple_models");
    if (runtime.model_summary === "api_configured") return t("model_api_configured");
    return t("model_deterministic");
  }

  function renderRunDetail() {
    const run = state.detail && state.detail.run;
    if (!run) {
      const selected = state.runs.find((item) => item.run_id === state.selectedRunId);
      byId("run-topic").textContent = selected ? selected.topic : "";
      byId("run-meta").textContent = "";
      byId("run-status").textContent = state.detailState === "loading" ? t("loadingDetail") : "";
      byId("run-status").className = "status-badge";
      byId("run-progress").querySelectorAll(".progress-step").forEach((step) => {
        step.classList.remove("done", "current");
      });
      renderRuntime(null);
      byId("discovery-panel").hidden = true;
      return;
    }
    byId("run-topic").textContent = run.topic;
    byId("run-meta").textContent = t("runMeta", {
      id: shortId(run.run_id),
      stage: t(run.current_stage || "unknown").replaceAll("_", " "),
      version: run.corpus_version ?? "—"
    });
    const badge = byId("run-status");
    badge.textContent = runStatusLabel(run);
    badge.className = `status-badge ${run.status || ""}`;
    const current = Math.max(1, stageGroups.findIndex((group) => group.includes(run.current_stage)) + 1);
    const progress = byId("run-progress");
    progress.setAttribute("aria-valuenow", String(current));
    progress.setAttribute("aria-label", t("workflowProgress", { current }));
    progress.querySelectorAll(".progress-step").forEach((step, index) => {
      step.classList.toggle("done", index < current - 1 || run.status === "completed");
      step.classList.toggle("current", index === current - 1 && run.status !== "completed");
    });
    renderRuntime(state.detail.runtime);
  }

  function renderResearchPlan() {
    const plan = state.detail?.research_plan;
    const panel = byId("research-plan");
    const fields = byId("saved-plan-fields");
    fields.replaceChildren();
    panel.hidden = !plan;
    byId("plan-empty").hidden = Boolean(plan);
    byId("plan-profile").textContent = plan ? t(`profile_${plan.profile}`) : "";
    if (!plan) return;
    for (const key of planFields) {
      const group = document.createElement("section");
      group.className = `plan-${key}`;
      const title = document.createElement("h3");
      title.textContent = t(key);
      const list = document.createElement("ul");
      for (const value of plan[key] || []) {
        const item = document.createElement("li");
        item.textContent = value;
        list.append(item);
      }
      group.append(title, list);
      fields.append(group);
    }
  }

  function renderAgentTimeline() {
    const events = state.detail?.agent_timeline;
    const panel = byId("agent-timeline");
    const latest = byId("timeline-latest");
    const list = byId("timeline-events");
    list.replaceChildren();
    latest.textContent = "";
    panel.hidden = !Array.isArray(events);
    if (panel.hidden || !events.length) {
      panel.open = false;
      if (!panel.hidden) latest.textContent = t("noAgentEvents");
      return;
    }
    // Keep the latest change in view, even on long resumed runs.
    for (const event of events.slice().reverse()) {
      const { agent_id, iteration, error_type } = event.payload;
      const status = t(event.event_type);
      const name = agent_id === "review_synthesizer" ? t(agent_id) : agent_id;
      if (!list.childElementCount) latest.textContent = `${name} · ${status}`;
      const row = document.createElement("li");
      row.dataset.event = event.event_type;
      const agent = document.createElement("strong");
      agent.textContent = name;
      const label = document.createElement("span");
      label.textContent = status;
      const meta = document.createElement("small");
      meta.textContent = [
        iteration == null ? "" : t("iteration", { number: iteration }),
        event.stage && t(event.stage).replaceAll("_", " "),
        safeDate(event.created_at), error_type
      ].filter(Boolean).join(" · ");
      row.append(agent, label, meta);
      if (agent_id === "review_synthesizer" && event.payload.input_reports) {
        const inputs = document.createElement("small");
        const reports = Object.keys(event.payload.input_reports);
        inputs.textContent = t("reportInputs") + ": " + reports.map((key) => t(key)).join(" · ");
        row.append(inputs);
      }
      list.append(row);
    }
  }

  function researchRounds() {
    const rounds = state.detail?.research_progress?.rounds;
    return Array.isArray(rounds) ? rounds : [];
  }

  function hasResearchGate() {
    const run = state.detail?.run;
    return run?.status === "waiting" && run.current_stage === "awaiting_research_approval";
  }

  function researchDecision() {
    const pending = state.detail?.research_progress?.pending_plan;
    if (!hasResearchGate() || pending != null) return null;
    const latest = researchRounds().at(-1);
    const submitted = state.submittedResearch;
    if (pending !== null || !latest?.plan_id
        || !["approved", "declined"].includes(latest.status)
        || (submitted && latest.plan_id !== submitted.planId)) {
      return { error: true, message: t("researchUnknown") };
    }
    if (submitted && latest.status !== submitted.status) {
      return { error: true, message: t("researchConflict", { status: t(latest.status) }) };
    }
    return { message: t(latest.status === "approved" ? "researchApproved" : "researchDeclined") };
  }

  function textNode(tag, value, className = "") {
    const node = document.createElement(tag);
    node.textContent = value;
    if (className) node.className = className;
    return node;
  }

  function metricValue(key, value) {
    if (key === "mode") return t("mode_" + value);
    if (key === "max_cost_usd" && value === null) return t("noCap");
    if (!Number.isFinite(value)) return t("unknown");
    if (key.endsWith("_ms")) {
      const unit = value < 1000 ? "millisecond" : value < 60000 ? "second" : "minute";
      const divisor = { millisecond: 1, second: 1000, minute: 60000 }[unit];
      return (value / divisor).toLocaleString(state.language, { style: "unit", unit, maximumFractionDigits: 2 });
    }
    if (key.endsWith("_usd")) return String(value);
    return value.toLocaleString(state.language);
  }

  function renderMetrics(list, data, keys) {
    list.replaceChildren();
    for (const key of keys) {
      const item = document.createElement("div");
      const value = metricValue(key, data?.[key]);
      item.append(textNode("dt", t(key)), textNode("dd", value, value === t("unknown") ? "muted" : ""));
      list.append(item);
    }
  }

  function researchList(values) {
    const list = document.createElement("ul");
    for (const value of values) {
      const item = document.createElement("li");
      if (typeof value === "string") item.textContent = value;
      else if (value?.kind) {
        item.append(textNode("strong", t("gap_" + value.kind)), " · ", value.area);
      } else continue;
      list.append(item);
    }
    return list;
  }

  function renderRoundFields(container, round) {
    container.replaceChildren();
    for (const [label, values] of [
      ["queries", round.queries], ["gaps", round.gaps], ["resolvedGaps", round.resolved_gaps]
    ]) {
      if (!Array.isArray(values) || !values.length) continue;
      const group = document.createElement("div");
      group.append(textNode("h4", t(label)), researchList(values));
      container.append(group);
    }
  }

  function renderResearchProgress() {
    const progress = state.detail?.research_progress;
    const pending = progress?.pending_plan;
    const rounds = researchRounds();
    const notice = byId("research-notice");
    const reviewing = state.detail?.run?.current_stage === "awaiting_corpus_approval"
      && candidateCounts().pending > 0;
    notice.textContent = researchDecision()?.message
      || (reviewing ? t(rounds.length ? "reviewSupplement" : "pending_candidates") : "");
    notice.hidden = !notice.textContent;
    byId("pending-research-plan").hidden = pending == null;
    const scope = byId("pending-research-scope");
    const limit = pending?.max_results ?? progress?.budget?.max_results;
    scope.textContent = pending ? [
      shortId(pending.plan_id),
      Array.isArray(pending.providers) ? pending.providers.join(", ") : "",
      limit ? t("max_results") + ": " + limit : ""
    ].filter(Boolean).join(" · ") : "";
    byId("pending-research-heading").textContent = pending
      ? t("researchApproval", { number: pending.round }) : "";
    renderRoundFields(byId("pending-research-fields"), pending || {});
    byId("progress-empty").hidden = Boolean(progress);
    byId("research-progress").hidden = !progress;
    const stop = byId("research-stop");
    stop.hidden = !progress?.stop_reason;
    stop.textContent = stop.hidden ? "" : t("stopReason") + ": " + t("stop_" + progress.stop_reason);
    const budget = progress?.budget;
    const limits = ["max_rounds", "max_queries", "max_results", "max_revisions", "timeout_minutes", "max_cost_usd"];
    renderMetrics(byId("research-budget"), budget, !budget ? [] : budget.mode === "off" ? ["mode"] : ["mode", ...limits]);

    const gaps = byId("research-gaps");
    gaps.replaceChildren();
    if (progress?.gaps?.length) gaps.append(researchList(progress.gaps));
    else if (progress) gaps.append(textNode("p", t("noGaps"), "muted"));
    const history = byId("research-rounds");
    const expanded = new Set(Array.from(history.querySelectorAll("details[open]"), (row) => row.dataset.plan));
    history.replaceChildren();
    if (progress && !rounds.length) history.append(textNode("p", t("noRounds"), "muted"));
    for (const round of rounds) {
      const title = t("roundNumber", { number: round.round }) + " · " + t(round.status);
      if (pending && pending.plan_id === round.plan_id) {
        history.append(textNode("strong", title, "round-pending"));
        continue;
      }
      const row = document.createElement("details");
      row.className = "run-insight";
      row.dataset.plan = round.plan_id;
      row.open = expanded.has(round.plan_id);
      const summary = textNode("summary", title);
      summary.append(textNode("span", t("roundCounts", {
        candidates: round.added_candidates ?? t("unknown"), papers: round.added_papers ?? t("unknown")
      }), "insight-note"));
      const fields = document.createElement("div");
      fields.className = "round-fields";
      renderRoundFields(fields, round);
      row.append(summary, fields);
      history.append(row);
    }

    const usage = progress?.usage;
    const totals = ["calls", "retries", "failures", "reused", "input_tokens", "output_tokens", "cost_usd"];
    renderMetrics(byId("research-usage"), usage, progress ? ["active_ms", "waiting_ms", ...totals] : []);
    const agents = byId("agent-usage");
    agents.replaceChildren();
    if (progress && !usage?.agents?.length) agents.append(textNode("p", t("noAgentEvents"), "muted"));
    for (const agent of usage?.agents || []) {
      const metrics = document.createElement("dl");
      metrics.className = "research-metrics";
      renderMetrics(metrics, agent, ["duration_ms", ...totals]);
      agents.append(textNode("h4", agent.agent_id), metrics);
    }
  }

  function discoverySummary() {
    return state.detail && state.detail.discovery_summary
      ? state.detail.discovery_summary
      : { enabled: false, issue: "not_run", providers: [], recommendations: [] };
  }

  function isZeroCandidateDiscovery() {
    const summary = discoverySummary();
    return summary.enabled && summary.issue === "zero_candidates";
  }

  function isZeroCandidateDiscoveryGate() {
    const run = state.detail && state.detail.run;
    return isZeroCandidateDiscovery()
      && discoverySummary().corpus_alignment?.status !== "empty"
      && run
      && run.status === "waiting"
      && run.current_stage === "awaiting_corpus_approval";
  }

  function renderDiscoverySummary() {
    const summary = discoverySummary();
    const panel = byId("discovery-panel");
    const shouldShow = Boolean(summary.enabled);
    panel.hidden = !shouldShow;
    if (!shouldShow) return;
    panel.classList.toggle("warning", summary.issue !== "ok");
    byId("discovery-summary-status").textContent = t(`discoveryIssue_${summary.issue || "not_run"}`);
    const run = state.detail && state.detail.run;
    const supplemental = researchRounds().length > 0;
    const messageKey = summary.issue === "zero_candidates" && run && run.status === "completed"
      ? "discoveryMessage_zero_candidates_completed"
      : `discoveryMessage_${summary.issue || "not_run"}`;
    byId("discovery-summary-message").hidden = supplemental
      && ["empty_corpus", "provider_failure", "zero_candidates"].includes(summary.issue);
    byId("discovery-summary-message").textContent = t(messageKey);

    const funnel = byId("discovery-funnel");
    funnel.replaceChildren();
    const funnelValues = summary.funnel || {};
    [
      ["funnelRaw", "raw_results"],
      ["funnelNormalized", "normalized"],
      ["funnelDeduplicated", "deduplicated"],
      ["funnelScreened", "screened"],
      ["funnelNew", "new_candidates"]
    ].forEach(([labelKey, valueKey]) => {
      const item = document.createElement("div");
      const label = document.createElement("dt");
      const value = document.createElement("dd");
      label.textContent = t(labelKey);
      value.textContent = String(Number(funnelValues[valueKey] || 0));
      item.append(label, value);
      funnel.append(item);
    });

    const providers = byId("discovery-provider-list");
    providers.replaceChildren();
    (summary.providers || []).forEach((provider) => {
      const item = document.createElement("div");
      item.className = "discovery-provider";
      const title = document.createElement("strong");
      title.textContent = provider.provider || t("unknown");
      const stats = document.createElement("span");
      stats.textContent = t("providerSummary", {
        provider: provider.provider || t("unknown"),
        queries: provider.queries || 0,
        results: provider.result_count || 0,
        failures: provider.failures || 0
      });
      item.append(title, stats);
      const categories = Array.isArray(provider.error_categories) ? provider.error_categories : [];
      if (categories.length) {
        const categoryLine = document.createElement("span");
        categoryLine.textContent = t("providerErrors", {
          errors: categories.map((category) => t(`providerErrorLabel_${category}`)).join(", ")
        });
        item.append(categoryLine);
      }
      if (provider.last_error_category) {
        const error = document.createElement("span");
        error.textContent = t(`providerError_${provider.last_error_category}`);
        item.append(error);
      }
      providers.append(item);
    });

    const attempts = byId("discovery-attempts");
    attempts.replaceChildren();
    const attemptHistory = state.detail && Array.isArray(state.detail.discovery_attempts)
      ? state.detail.discovery_attempts
      : [];
    if (attemptHistory.length) {
      const heading = document.createElement("strong");
      heading.textContent = t("discoveryAttempts");
      attempts.append(heading);
      attemptHistory.slice().reverse().slice(0, 5).forEach((attempt, index) => {
        const line = document.createElement("span");
        line.textContent = t("attemptSummary", {
          number: attemptHistory.length - index,
          status: t(attempt.status || "unknown"),
          providers: (attempt.providers || []).join(", ") || t("unknown")
        });
        attempts.append(line);
      });
    }

    const recommendations = byId("discovery-recommendations");
    recommendations.replaceChildren();
    const hints = supplemental ? [] : summary.recommendations || [];
    hints.forEach((key) => {
      const item = document.createElement("li");
      item.textContent = t(`recommendation_${key}`);
      recommendations.append(item);
    });
    recommendations.hidden = recommendations.childElementCount === 0;
  }

  function candidateCounts() {
    const stored = state.detail ? state.detail.candidate_counts || {} : {};
    const all = Object.values(stored).reduce((sum, value) => sum + Number(value || 0), 0);
    return {
      pending: Number(stored.pending || 0),
      recommended: state.detail
        ? (state.detail.candidates || []).filter(
            (candidate) => candidate.recommendation === "include"
          ).length
        : 0,
      approved: Number(stored.approved || 0),
      all
    };
  }

  function evidenceClaims() {
    return state.detail && state.detail.evidence && Array.isArray(state.detail.evidence.claims)
      ? state.detail.evidence.claims : [];
  }

  function selectedClaim() {
    return evidenceClaims().find((claim) => claim.claim_id === state.selectedClaimId) || null;
  }

  function resetClaimForm() {
    state.evidenceChanged = false;
    byId("evidence-decision-reason").value = "";
    byId("pdf-import-path").value = "";
    byId("pdf-import-citation").replaceChildren();
  }

  const verdictOrder = [
    "contradicted", "missing_citation", "full_text_unavailable", "not_found",
    "uncertain", "partially_supported", "supported"
  ];

  function verificationResults(claim) {
    return Array.isArray(claim.verifications) ? claim.verifications : [];
  }

  function evidenceIdentity(claim) {
    const results = verificationResults(claim).map(
      (result) => [result.fingerprint, result.citation_key, result.status, result.blocking]
    );
    return JSON.stringify([claim.text, claim.original_text, claim.verification_fingerprints, results]);
  }

  function evidenceSearchLimit() {
    const progress = state.detail?.research_progress;
    const budget = progress?.budget;
    if (!["manual", "auto"].includes(budget?.mode)) return "mode_off";
    if (progress.stop_reason && progress.stop_reason !== "gaps_resolved") return "stop_" + progress.stop_reason;
    if (!(researchRounds().length < budget.max_rounds)) return "stop_round_limit";
    const usage = progress.usage;
    if (usage?.active_ms >= budget.timeout_minutes * 60000) return "stop_timeout";
    if (budget.max_cost_usd != null) {
      if (!Number.isFinite(usage?.cost_usd)) return "stop_cost_unknown";
      if (usage.cost_usd >= budget.max_cost_usd) return "stop_cost_limit";
    }
    return null;
  }

  function needsReview(claim) {
    if (!claim.blocking || !claim.decision) return claim.blocking;
    if (claim.decision.action !== "request_search" || !atEvidenceGate() || !evidenceSearchLimit()) return false;
    // A proposal recorded before an interruption already owns its round.
    return !researchRounds().some((round) => round.decision_ids?.includes(claim.decision.decision_id));
  }

  function claimVerdict(claim) {
    const results = verificationResults(claim);
    const statuses = new Set(results.map((result) => result.status));
    if (claim.requires_citation) {
      const keys = claim.citation_keys?.length ? claim.citation_keys : [null];
      if (keys.length !== results.length || keys.some((key) => !results.some((item) => item.citation_key === key))) {
        statuses.add("uncertain");
      }
    }
    return verdictOrder.find((status) => statuses.has(status))
      || results[0]?.status || "unverified";
  }

  function hasConflict(result) {
    return Array.isArray(result.audit?.conflicts) && result.audit.conflicts.length > 0;
  }

  function openClaim(claim) {
    if (state.pending) return;
    if (state.selectedClaimId !== claim.claim_id) resetClaimForm();
    state.selectedClaimId = claim.claim_id;
    if (state.view !== "evidence") {
      state.evidenceFilter = "all";
      selectView(byId("tab-evidence"));
    } else {
      renderEvidence();
      renderCandidateDetail();
    }
    byId("evidence-claim-title").focus();
  }

  function renderEvidenceMetrics(evidence) {
    const metrics = evidence.metrics;
    const list = byId("evidence-metrics");
    list.replaceChildren();
    const add = (label, value) => {
      const metric = document.createElement("div");
      metric.append(textNode("dt", t(label)), textNode("dd", value));
      list.append(metric);
    };
    if (metrics) {
      add("coverage", metrics.coverage.toLocaleString(state.language, {
        style: "percent", maximumFractionDigits: 1
      }));
      add("verification_supported", metrics.supported + "/" + metrics.total);
      add("conflicts", metrics.conflict_count);
    }
    add("parsedDocuments", (evidence.parsed_document_count || 0) + "/" + (evidence.document_count || 0));
    const counts = byId("evidence-status-counts");
    counts.textContent = verdictOrder.filter((status) => metrics?.status_counts?.[status])
      .map((status) => t("verification_" + status) + ": " + metrics.status_counts[status]).join(" · ");
    counts.hidden = !counts.textContent;
    const mode = byId("evidence-mode");
    mode.hidden = !evidence.verification_mode;
    mode.textContent = mode.hidden ? "" : t("verificationMode_" + evidence.verification_mode);
  }

  function renderEvidence() {
    const evidence = state.detail?.evidence;
    const claims = evidenceClaims();
    const links = byId("survey-claim-links");
    links.replaceChildren();
    byId("survey-claims").hidden = !claims.length;
    if (state.view === "results") {
      claims.forEach((claim) => {
        const link = textNode("button", claim.text, "text-button");
        link.type = "button";
        link.disabled = state.pending;
        link.addEventListener("click", () => openClaim(claim));
        links.append(link);
      });
    }
    const body = byId("evidence-body");
    const focused = body.contains(document.activeElement) ? document.activeElement.dataset.claim : null;
    body.replaceChildren();
    byId("evidence-panel").hidden = !evidence?.enabled;
    byId("evidence-unavailable").hidden = Boolean(evidence?.enabled);
    if (!evidence?.enabled || state.view !== "evidence") return;
    byId("evidence-summary").textContent = t("evidenceSummary", {
      documents: Number(evidence.document_count || 0),
      claims: claims.length,
      blocking: claims.filter(needsReview).length
    });
    renderEvidenceMetrics(evidence);
    const filter = byId("evidence-filter");
    const options = [
      new Option(t("allClaims"), "all"), new Option(t("needsReview"), "blocking"),
      new Option(t("conflicts"), "conflicts")
    ];
    for (const status of [...verdictOrder, "unverified"]) {
      options.push(new Option(t("verification_" + status), status));
    }
    filter.replaceChildren(...options);
    filter.value = state.evidenceFilter;
    filter.disabled = state.pending || !claims.length;
    const visible = claims.filter((claim) => {
      if (filter.value === "all") return true;
      if (filter.value === "blocking") return needsReview(claim);
      if (filter.value === "conflicts") return verificationResults(claim).some(hasConflict);
      return filter.value === claimVerdict(claim);
    });
    byId("evidence-count").textContent = visible.length + " / " + claims.length;
    byId("evidence-empty").hidden = visible.length !== 0;
    byId("evidence-empty").textContent = t(claims.length ? "noMatches" : "noEvidenceClaims");
    visible.forEach((claim) => {
      const results = verificationResults(claim);
      const row = document.createElement("tr");
      row.className = "candidate-row evidence-row";
      row.dataset.claim = claim.claim_id;
      row.tabIndex = state.pending ? -1 : 0;
      row.setAttribute("aria-disabled", String(state.pending));
      const selected = claim.claim_id === state.selectedClaimId;
      row.classList.toggle("selected", selected);
      row.setAttribute("aria-selected", String(selected));
      row.classList.toggle("blocking", Boolean(needsReview(claim)));
      const keys = new Set([...(claim.citation_keys || []), ...results.map((item) => item.citation_key).filter(Boolean)]);
      const pages = new Set(results.flatMap((item) => item.evidence_pages || []));
      const title = labeledCell(claim.text, "claim");
      if (claim.section) title.append(textNode("small", claim.section));
      const status = labeledCell(t("verification_" + claimVerdict(claim)), "status");
      if (results.some(hasConflict)) status.append(textNode("small", t("crossStudy"), "conflict-label"));
      if (needsReview(claim)) status.append(textNode("small", t("needsReview")));
      else if (claim.decision) status.append(textNode("small", t("reviewed"), "score"));
      row.append(title, labeledCell([...keys].join(", ") || t("noCitation"), "citation"),
        status, labeledCell([...pages].join(", ") || "—", "pages"));
      row.addEventListener("click", () => openClaim(claim));
      row.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          openClaim(claim);
        }
      });
      body.append(row);
      if (focused === claim.claim_id) row.focus({ preventScroll: true });
    });
  }

  function hasDiscoveryActivity() {
    const summary = discoverySummary();
    if (summary.enabled) return true;
    const events = state.detail ? state.detail.events || [] : [];
    return events.some((event) => (
      event.stage === "discovering"
      || event.event_type === "query_started"
      || event.event_type === "query_completed"
      || event.event_type === "provider_failed"
    ));
  }

  function renderCandidates() {
    const body = byId("candidates-body");
    body.replaceChildren();
    const candidates = state.candidates;
    const counts = candidateCounts();
    document.querySelectorAll("[data-filter]").forEach((button) => {
      const filter = button.dataset.filter;
      button.textContent = `${t(filter)} ${counts[filter]}`;
      const active = filter === state.filter;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    byId("candidate-count").textContent = t("deduplicatedCount", { count: counts.all });
    const showDiscoveryEmpty = !researchRounds().length && candidates.length === 0
      && counts.all === 0
      && ["zero_candidates", "provider_failure"].includes(discoverySummary().issue);
    byId("candidates-empty").hidden = candidates.length !== 0 || showDiscoveryEmpty;
    byId("discovery-empty").hidden = !showDiscoveryEmpty;
    byId("discovery-empty-hint").textContent = t(
      discoverySummary().corpus_alignment?.status === "empty" ? "empty_corpus" : "discoveryEmptyHint"
    );
    candidates.forEach((candidate) => body.append(candidateRow(candidate)));
  }

  function candidateRow(candidate) {
    const row = document.createElement("tr");
    row.className = "candidate-row";
    row.tabIndex = 0;
    row.classList.toggle("selected", candidate.candidate_id === state.selectedCandidateId);
    row.setAttribute("aria-selected", String(candidate.candidate_id === state.selectedCandidateId));
    const paper = document.createElement("td");
    const title = document.createElement("div");
    title.className = "paper-title";
    title.textContent = candidate.title;
    const authors = document.createElement("div");
    authors.className = "paper-authors";
    authors.textContent = (candidate.authors || []).join(", ");
    paper.append(title, authors);
    row.append(
      paper,
      labeledCell(candidate.year || "—", "year"),
      labeledCell(providerLabel(candidate), "source"),
      labeledCell(Number(candidate.relevance_score || 0).toFixed(2), "score", "score"),
      labeledCell(t(candidate.status || "unknown"), "status")
    );
    const select = () => {
      if (state.selectedCandidateId !== candidate.candidate_id) {
        resetCandidateForm();
      }
      state.selectedCandidateId = candidate.candidate_id;
      renderCandidates();
      renderCandidateDetail();
    };
    row.addEventListener("click", select);
    row.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        select();
      }
    });
    return row;
  }

  function labeledCell(value, labelKey, className = "") {
    const cell = document.createElement("td");
    cell.textContent = String(value);
    cell.dataset.label = t(labelKey);
    if (className) cell.className = className;
    return cell;
  }

  function providerLabel(candidate) {
    const providers = candidate.provenance || [];
    const hasArxiv = candidate.arxiv_id || providers.some((value) => String(value).toLowerCase().includes("arxiv"));
    const hasS2 = candidate.semantic_scholar_id || providers.some((value) => String(value).toLowerCase().includes("semantic"));
    if (hasArxiv && hasS2) return "arXiv + S2";
    if (hasArxiv) return "arXiv";
    if (hasS2) return "S2";
    return providers.join(", ") || "—";
  }

  function selectedCandidate() {
    return state.candidates.find(
      (candidate) => candidate.candidate_id === state.selectedCandidateId
    ) || null;
  }

  function renderCandidateDetail() {
    const candidate = state.view === "literature" && selectedCandidate();
    const claim = state.view === "evidence" && state.detail?.evidence?.enabled && selectedClaim();
    const aside = byId("candidate-detail");
    aside.hidden = state.view !== "literature";
    aside.setAttribute("aria-labelledby", candidate ? "candidate-title" : "candidate-state-title");
    byId("workbench-shell").classList.toggle("wide-view", aside.hidden);
    const run = state.detail && state.detail.run;
    const approvalGateOpen = Boolean(
      run
      && run.status === "waiting"
      && run.current_stage === "awaiting_corpus_approval"
    );
    byId("candidate-empty").hidden = Boolean(candidate);
    byId("candidate-content").hidden = !candidate;
    byId("evidence-workspace").hidden = !claim;
    byId("evidence-detail").hidden = !claim;
    if (!claim) clearPdf();
    byId("approval-form").querySelectorAll("input, textarea, button").forEach((control) => {
      control.disabled = state.pending
        || (Boolean(state.candidateRefreshError || state.detailError) && control.tagName === "BUTTON")
        || !candidate
        || candidate.status !== "pending"
        || !approvalGateOpen;
    });
    if (claim) {
      renderClaimDetail(claim);
      return;
    }
    if (!candidate) {
      const title = byId("candidate-state-title");
      const message = byId("candidate-state-message");
      if (state.detailState === "loading") {
        title.textContent = t("loadingDetail");
        message.textContent = "";
      } else if (state.detailState === "error") {
        title.textContent = t("detailLoadFailed");
        message.textContent = state.detailError;
      } else {
        title.textContent = t("selectCandidate");
        message.textContent = t("selectCandidateHint");
      }
      return;
    }
    byId("candidate-title").textContent = candidate.title;
    const meta = [candidate.venue, candidate.year, (candidate.authors || []).join(", ")].filter(Boolean);
    byId("candidate-meta").textContent = meta.join(" · ");
    byId("candidate-abstract").textContent = candidate.abstract || t("noAbstract");
    byId("candidate-recommendation").textContent = `${t(candidate.recommendation)} · ${Number(candidate.relevance_score || 0).toFixed(2)}`;
    renderIdentifiers(candidate);
  }

  function passagePages(passage) {
    if (!passage?.page_start) return "";
    const end = passage.page_end;
    return t(end && end !== passage.page_start ? "pages" : "page") + " " + passage.page_start + (end && end !== passage.page_start ? "–" + end : "");
  }

  function clearPdf() {
    state.pdf?.request?.abort();
    state.pdf = null;
    byId("pdf-viewer").hidden = true;
    byId("pdf-sheet").replaceChildren();
    byId("pdf-source").replaceChildren();
  }

  function syncPdf(claim, sources, initialIndex = 0) {
    if (state.stopped) return;
    if (!sources.length || byId("evidence-text-only").checked || state.importingPdf
        || state.detailError || state.candidateRefreshError) {
      clearPdf();
      return;
    }
    // Polls with identical evidence must preserve the reader's page, zoom and scroll.
    const key = JSON.stringify([state.selectedRunId, claim.claim_id, evidenceIdentity(claim), sources]);
    const changed = key !== state.pdf?.key;
    if (changed) {
      clearPdf();
      state.pdf = { key, sources, index: 0, zoom: 100 };
    }
    const pdf = state.pdf;
    const select = byId("pdf-source");
    if (changed || pdf.language !== state.language) {
      pdf.language = state.language;
      select.replaceChildren(...sources.map(({ citation, passage }, i) => new Option(
        [i + 1 + ". " + (citation || t("noCitation")), passagePages(passage)]
          .filter(Boolean).join(" · "), String(i)
      )));
      select.selectedIndex = pdf.index;
      select.disabled = sources.length === 1;
    }
    byId("pdf-viewer").hidden = false;
    if (changed) selectPdfSource(initialIndex);
    else if (pdf.request?.signal.aborted) loadPdfPage(pdf.number);
    else renderPdfControls();
  }

  function selectPdfSource(index) {
    const pdf = state.pdf;
    if (!pdf?.sources[index]) return;
    pdf.index = index;
    pdf.count = null;
    byId("pdf-source").selectedIndex = index;
    loadPdfPage(pdf.sources[index].page);
  }

  function validHighlight(box) {
    if (!Array.isArray(box) || box.length !== 4 || !box.every(Number.isFinite)) return false;
    const [x, y, w, h] = box;
    return x >= 0 && y >= 0 && w > 0 && h > 0 && x + w <= 1 && y + h <= 1;
  }

  async function fetchPdfPage(path, signal) {
    // An aborted fetch may still occupy a server render slot. Retry only the latest page.
    for (let attempt = 0; !signal.aborted; attempt++) {
      try {
        return await api(path, { signal, cache: "no-store" });
      } catch (error) {
        if (signal.aborted || error.code !== "pdf_viewer_busy" || attempt >= 2) throw error;
        await new Promise((resolve) => setTimeout(resolve, 1000));
      }
    }
  }

  async function loadPdfPage(number) {
    const pdf = state.pdf;
    if (!pdf || !Number.isSafeInteger(number) || number < 1 || (pdf.count && number > pdf.count)) return;
    pdf.request?.abort();
    const request = new AbortController();
    pdf.request = request;
    pdf.number = number;
    pdf.page = null;
    const sheet = byId("pdf-sheet");
    sheet.replaceChildren();
    byId("pdf-page").value = number;
    renderPdfControls();
    const { passage } = pdf.sources[pdf.index];
    const query = passage.chunk_id ? "?chunk_id=" + encodeURIComponent(passage.chunk_id) : "";
    const path = apiPaths.runs + "/" + encodeURIComponent(state.selectedRunId)
      + "/documents/" + encodeURIComponent(passage.document_id) + "/pages/" + number + query;
    try {
      const data = await fetchPdfPage(path, request.signal);
      if (request.signal.aborted) return;
      if (data.document_id !== passage.document_id || data.page_number !== number
          || !Number.isSafeInteger(data.page_count) || data.page_count < number
          || typeof data.image !== "string" || !data.image.startsWith("data:image/png;base64,")) {
        throw new Error("Invalid PDF page");
      }
      const image = new Image();
      image.src = data.image;
      await image.decode();
      if (request.signal.aborted) return;
      const boxes = data.precise === true && Array.isArray(data.highlights)
        ? data.highlights.filter(validHighlight) : [];
      sheet.append(image);
      for (const [x, y, width, height] of boxes) {
        const mark = textNode("span", "", "pdf-highlight");
        mark.style.left = x * 100 + "%";
        mark.style.top = y * 100 + "%";
        mark.style.width = width * 100 + "%";
        mark.style.height = height * 100 + "%";
        sheet.append(mark);
      }
      pdf.count = data.page_count;
      pdf.page = { source: data.source, quality: data.quality, precise: boxes.length > 0 };
    } catch (_) {
      if (request.signal.aborted) return;
      sheet.replaceChildren();
    }
    pdf.request = null;
    renderPdfControls();
    positionPdf();
  }

  function positionPdf() {
    const viewport = byId("pdf-viewport");
    const mark = viewport.querySelector(".pdf-highlight");
    viewport.scrollTop = mark ? mark.offsetTop - viewport.clientHeight / 3 : 0;
    viewport.scrollLeft = mark ? mark.offsetLeft - viewport.clientWidth / 6 : 0;
  }

  function renderPdfControls() {
    const { page, number, count, zoom, request, sources, index } = state.pdf;
    const field = byId("pdf-page");
    field.disabled = !count;
    field.max = count || "";
    byId("pdf-count").textContent = "/ " + (count || "…");
    byId("pdf-prev").disabled = !count || number <= 1;
    byId("pdf-next").disabled = !count || number >= count;
    byId("pdf-zoom-in").disabled = !page || zoom >= 300;
    byId("pdf-zoom-out").disabled = !page || zoom <= 50;
    byId("pdf-fit").disabled = !page;
    byId("pdf-fit").textContent = zoom + "%";
    byId("pdf-sheet").style.width = zoom + "%";
    byId("pdf-viewport").hidden = !page && !request;
    byId("pdf-viewport").setAttribute("aria-busy", String(Boolean(request)));
    byId("pdf-retry").hidden = Boolean(request || page);
    const status = byId("pdf-status");
    status.classList.toggle("precise", Boolean(page?.precise));
    if (!page) {
      status.textContent = t(request ? "pageLoading" : "pageFailed", { number });
      return;
    }
    byId("pdf-sheet").firstElementChild.alt = t("pageAlt", {
      citation: sources[index].citation || t("noCitation"), number
    });
    const source = ["native", "ocr"].includes(page.source) ? page.source : "unavailable";
    const quality = Number.isFinite(page.quality) ? t("pdfQuality", { value: page.quality.toFixed(2) }) : "";
    status.textContent = [t("pdf_" + source), quality, t(page.precise ? "pagePrecise" : "pageImprecise")]
      .filter(Boolean).join(" · ");
  }

  function renderVerification(result, sources) {
    const section = document.createElement("section");
    section.className = "evidence-result";
    const audit = result.audit || {};
    const passages = Array.isArray(result.evidence) ? result.evidence : [];
    const heading = [result.citation_key || t("noCitation"), t("verification_" + result.status)];
    if (result.evidence_pages?.length) heading.push(t(result.evidence_pages.length === 1 ? "page" : "pages") + " " + result.evidence_pages.join(", "));
    section.append(textNode("h3", heading.join(" · ")));
    const grade = audit.evidence_grade || passages.find((item) => item.evidence_grade)?.evidence_grade;
    const graded = ["A", "B", "C", "D", "E"].includes(grade);
    const badge = textNode("span", graded
      ? t("evidenceGrade", { grade }) + " · " + t("grade_" + grade) : t("noGrade"), "evidence-grade");
    if (graded) badge.dataset.grade = grade;
    section.append(badge);
    if (result.reason && !(hasConflict(result) && audit.conflicts.some((item) => item.reason === result.reason))) {
      section.append(textNode("p", result.reason));
    }
    for (const step of ["deterministic", "semantic", "adjudication"]) {
      const status = audit[step + "_status"];
      const reason = audit[step + "_reason"];
      if (!status && !reason) continue;
      const line = textNode("p", "", "audit-step");
      line.append(textNode("strong", [t(step), status && t("verification_" + status)].filter(Boolean).join(" · ")));
      if (reason) line.append(document.createTextNode(" " + reason));
      section.append(line);
    }
    if (hasConflict(result)) {
      for (const conflict of audit.conflicts) {
        const other = evidenceClaims().find((item) => item.claim_id === conflict.claim_id);
        const hint = textNode("div", "", "conflict-hint");
        const kind = ["direction", "value"].includes(conflict.kind) ? t("conflict_" + conflict.kind) : conflict.kind;
        const reason = conflict.reason === messages.en.conflictWarning ? t("conflictWarning") : conflict.reason;
        hint.append(textNode("strong", [t("crossStudy"), conflict.citation_key, kind].filter(Boolean).join(" · ")),
          textNode("p", reason));
        if (other) hint.append(textNode("span", other.text));
        else if (conflict.claim_id) hint.append(textNode("span", conflict.claim_id));
        section.append(hint);
      }
    }
    // Quotes can lie outside the truncated passage preview. Keep the verified text intact.
    for (const field of ["quotes", "adjudication_quotes"]) {
      for (const quote of Array.isArray(audit[field]) ? audit[field] : []) {
        const source = passages.find((item) => item.chunk_id === quote.chunk_id);
        if (!source) continue;
        const label = field === "quotes" ? t("exactQuote") : t("adjudication") + " · " + t("exactQuote");
        section.append(textNode("h4", [label, passagePages(source)].filter(Boolean).join(" · ")),
          textNode("blockquote", quote.text, "exact-quote"), textNode("small", quote.chunk_id));
      }
    }
    const checks = Array.isArray(audit.passage_checks) ? audit.passage_checks : [];
    for (const passage of passages) {
      section.append(textNode("h4", [t("passage"), passagePages(passage)].filter(Boolean).join(" · ")),
        textNode("blockquote", passage.text));
      if (passage.chunk_id) section.append(textNode("small", passage.chunk_id));
      const page = passage.page_start || passage.provenance?.[0]?.page_number;
      if (typeof passage.document_id === "string" && passage.document_id && Number.isSafeInteger(page) && page > 0) {
        const index = sources.push({ citation: result.citation_key, passage, page }) - 1;
        const button = textNode("button", t("openPdf"), "wb-btn open-pdf");
        button.type = "button";
        button.disabled = evidenceBusy();
        button.setAttribute("aria-controls", "pdf-viewer");
        button.addEventListener("click", () => {
          byId("evidence-text-only").checked = false;
          if (!state.pdf) syncPdf(selectedClaim(), sources, index);
          else if (state.pdf.index !== index || state.pdf.number !== page || (!state.pdf.page && !state.pdf.request)) {
            selectPdfSource(index);
          }
          positionPdf();
          byId("pdf-heading").focus({ preventScroll: true });
          byId("pdf-viewer").scrollIntoView({ block: "nearest" });
        });
        section.append(button);
      }
      const check = checks.find((item) => item.chunk_id === passage.chunk_id);
      if (check && (check.status !== audit.deterministic_status || check.reason !== (audit.deterministic_reason || result.reason))) {
        section.append(textNode("p", [t("deterministic"), t("verification_" + check.status), check.reason]
          .filter(Boolean).join(" · ")));
      }
    }
    return section;
  }

  const decisionLabels = {
    require_revision: "requireRevision", accept_risk: "acceptRisk",
    request_search: "requestSearch", acknowledge_conflict: "acknowledgeConflict"
  };

  function evidenceOptions(claim) {
    const actions = new Set();
    const notices = [];
    const replacing = claim.decision?.action === "request_search";
    const blockers = verificationResults(claim).filter((item) => item.blocking);
    if (!claim.blocking || (claim.decision && !replacing) || !blockers.length) return { actions, notices };
    if (state.detail.run.revision_count >= 2) notices.push(t("revisionLimit"));
    else actions.add("require_revision");
    if (blockers.every((item) => item.status === "full_text_unavailable")) actions.add("accept_risk");
    if (blockers.every((item) => item.status === "supported" && hasConflict(item))) {
      actions.add("acknowledge_conflict");
    }
    if (blockers.every((item) => ["not_found", "partially_supported"].includes(item.status))) {
      const limit = evidenceSearchLimit();
      if (!limit && !replacing) actions.add("request_search");
      if (limit && needsReview(claim) && (replacing || limit !== "mode_off")) {
        notices.push(t("searchUnavailable", { reason: t(limit) }));
      }
    }
    if (replacing && actions.has("require_revision")) notices.push(t("replaceSearch"));
    if (!actions.size && needsReview(claim)) notices.push(t("revisionRecovery"));
    return { actions, notices };
  }

  function atEvidenceGate() {
    const run = state.detail?.run;
    return run?.status === "waiting" && run.current_stage === "awaiting_evidence_review";
  }

  function evidenceBusy() {
    return Boolean(state.pending || state.deletingRun || state.detailError || state.candidateRefreshError);
  }

  function renderClaimDetail(claim) {
    byId("evidence-claim-text").textContent = claim.text;
    byId("evidence-claim-meta").textContent = [
      claim.section, claim.claim_type && t("claim_" + claim.claim_type),
      claim.original_text && Number.isInteger(claim.clause_index) && t("clause", { number: claim.clause_index + 1 })
    ].filter(Boolean).join(" · ");
    byId("evidence-source").hidden = !claim.original_text;
    byId("evidence-source-text").textContent = claim.original_text || "";
    const container = byId("evidence-results");
    const results = verificationResults(claim);
    const sources = [];
    container.replaceChildren(...results.map((result) => renderVerification(result, sources)));
    syncPdf(claim, sources);
    if (claim.decision) {
      const { action, reason } = claim.decision;
      container.append(textNode("p", t(decisionLabels[action]) + ": " + reason, "evidence-history-note"));
    } else if (claim.decision_history?.length) {
      container.append(textNode("p", t("evidenceDecisionSuperseded"), "evidence-history-note"));
    }
    const gateOpen = atEvidenceGate();
    const { actions, notices } = evidenceOptions(claim);
    const notice = byId("evidence-notice");
    if (gateOpen && claim.decision && !evidenceClaims().some(needsReview)) notices.push(t("resumeEvidence"));
    if (state.evidenceChanged) notices.unshift(t("evidenceChanged"));
    notice.textContent = state.detailError || state.candidateRefreshError ? t("evidenceStale")
      : gateOpen ? notices.join(" ") : "";
    notice.hidden = !notice.textContent;
    const decisionForm = byId("evidence-decision-form");
    decisionForm.hidden = !gateOpen || !actions.size;
    byId("require-revision-button").hidden = !actions.has("require_revision");
    byId("accept-risk-button").hidden = !actions.has("accept_risk");
    byId("request-search-button").hidden = !actions.has("request_search");
    byId("acknowledge-conflict-button").hidden = !actions.has("acknowledge_conflict");
    decisionForm.querySelectorAll("textarea, button").forEach((control) => {
      control.disabled = evidenceBusy() || decisionForm.hidden || control.hidden;
    });
    const unavailable = results.filter((item) => item.status === "full_text_unavailable" && item.citation_key);
    const importForm = byId("pdf-import-form");
    importForm.hidden = !gateOpen || !unavailable.length;
    const select = byId("pdf-import-citation");
    const previous = select.value;
    select.replaceChildren(...unavailable.map((item) => new Option(item.citation_key, item.citation_key)));
    if (unavailable.some((item) => item.citation_key === previous)) select.value = previous;
    importForm.dataset.citationKey = select.value;
    importForm.querySelectorAll("input, select, button").forEach((control) => {
      control.disabled = evidenceBusy() || importForm.hidden;
    });
  }

  function renderIdentifiers(candidate) {
    const container = byId("candidate-identifiers");
    container.replaceChildren();
    const identifiers = [
      candidate.doi ? `DOI: ${candidate.doi}` : null,
      candidate.arxiv_id ? `arXiv: ${candidate.arxiv_id}` : null,
      candidate.semantic_scholar_id ? `Semantic Scholar: ${candidate.semantic_scholar_id}` : null
    ].filter(Boolean);
    identifiers.forEach((value) => {
      const line = document.createElement("p");
      line.textContent = value;
      container.append(line);
    });
    (candidate.source_urls || []).forEach((url) => {
      const link = document.createElement("a");
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = url;
      container.append(link);
    });
    if (candidate.open_access_pdf_url) {
      const link = document.createElement("a");
      link.href = candidate.open_access_pdf_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = candidate.open_access_pdf_url;
      container.append(link);
    }
    if (!container.childElementCount) container.textContent = t("noIdentifiers");
  }

  function canRetryDiscovery() {
    const run = state.detail?.run;
    if (!run || state.detailError || researchRounds().length || state.detail?.research_progress?.pending_plan != null) {
      return false;
    }
    return (run.status === "waiting" && run.current_stage === "awaiting_corpus_approval")
      || (run.status === "retry_wait" && run.current_stage === "discovering");
  }

  function updateActions() {
    const run = state.detail && state.detail.run;
    const hasRun = Boolean(run);
    const mutationPending = state.pending || state.deletingRun;
    byId("close-discovery-button").textContent = isZeroCandidateDiscoveryGate()
      ? t("continueSeedCorpus")
      : t("closeDiscovery");
    byId("events-button").disabled = !hasRun || mutationPending;
    const hasSurvey = Boolean(state.detail && state.detail.outputs && state.detail.outputs.survey_available);
    byId("preview-run-button").disabled = !hasSurvey || mutationPending;
    byId("download-survey-button").disabled = !hasSurvey || mutationPending;
    byId("export-run-button").disabled = !hasRun || mutationPending;
    byId("cancel-run-button").disabled = !hasRun || mutationPending || terminalRunStatuses.has(run && run.status);
    byId("delete-run-button").disabled =
      !hasRun || mutationPending || !deletableRunStatuses.has(run && run.status);
    byId("resume-run-button").disabled = !hasRun || mutationPending || ["active", "completed", "cancelled"].includes(run && run.status);
    const unresolvedEvidence = hasRun
      && run.current_stage === "awaiting_evidence_review"
      && (state.candidateRefreshError || evidenceClaims().some(needsReview));
    const atCorpusGate = run?.current_stage === "awaiting_corpus_approval";
    const counts = candidateCounts();
    const corpusBlocked = atCorpusGate && (counts.pending > 0
      || (counts.approved === 0 && discoverySummary().corpus_alignment?.status === "empty"));
    const plan = state.detail?.research_progress?.pending_plan;
    if (unresolvedEvidence || corpusBlocked || state.detailError || plan != null
        || researchDecision()?.error) byId("resume-run-button").disabled = true;
    const canDecide = hasResearchGate() && !mutationPending && !state.detailError
      && typeof plan?.plan_id === "string" && plan.plan_id.trim()
      && Array.isArray(plan.queries) && plan.queries.length
      && plan.queries.every((query) => typeof query === "string" && query.trim());
    byId("approve-research-button").disabled = !canDecide;
    byId("decline-research-button").disabled = !canDecide;
    byId("close-discovery-button").disabled = !atCorpusGate || mutationPending || corpusBlocked
      || Boolean(state.detailError) || plan != null;
    const retryDisabled = mutationPending || !canRetryDiscovery();
    byId("retry-discovery-button").hidden = researchRounds().length > 0 || plan != null;
    byId("retry-discovery-button").disabled = retryDisabled;
    byId("retry-discovery-form").querySelector('[type="submit"]').disabled = retryDisabled;
    byId("new-run-button").disabled = mutationPending;
    byId("empty-new-run-button").disabled = mutationPending;
    updateNewRunControls();
    document.querySelectorAll(".run-button").forEach((link) => {
      const disabled = state.pending || state.deletingRun;
      link.setAttribute("aria-disabled", String(disabled));
      link.classList.toggle("disabled", disabled);
    });
    document.querySelectorAll("[data-filter]").forEach((button) => {
      button.disabled = !hasRun || mutationPending;
    });
  }

  async function selectRun(runId) {
    if (runId === state.selectedRunId) return;
    state.manualSelectionVersion += 1;
    const generation = beginRunSelection(runId);
    await loadRunDetail(runId, generation);
  }

  function matchingStartRun(startJob) {
    if (!startJob) return null;
    return state.runs.find((run) => {
      if (run.run_id === startJob.resultRunId) return true;
      if (run.topic !== startJob.topic) return false;
      const createdAt = new Date(run.created_at).getTime();
      return Number.isFinite(createdAt)
        && createdAt >= startJob.submittedAtMs - 5000;
    }) || null;
  }

  function canAutoSelectStartJob(startJob) {
    return Boolean(startJob)
      && !startJob.autoSelected
      && !state.selectedRunId
      && state.manualSelectionVersion === startJob.selectionVersion;
  }

  async function refreshStartJobRuns(jobId) {
    const startJob = state.startJobs.get(jobId);
    await loadRuns({ preserveSelection: true, force: true });
    if (!canAutoSelectStartJob(startJob)) return;
    const run = matchingStartRun(startJob);
    if (!run) return;
    startJob.autoSelected = true;
    if (run.run_id === state.selectedRunId) return;
    const generation = beginRunSelection(run.run_id);
    await loadRunDetail(run.run_id, generation);
  }

  async function withPending(operation) {
    if (state.pending) return;
    state.pending = true;
    updateActions();
    renderEvidence();
    renderCandidateDetail();
    showFeedback("");
    try {
      await operation();
    } catch (error) {
      if (byId("new-run-dialog").open) {
        newRunError(error.code === "invalid_request" && state.planPreview
          ? t("planInvalid") : errorMessage(error));
      } else {
        showFeedback(errorMessage(error), true);
      }
    } finally {
      state.pending = false;
      updateActions();
      renderEvidence();
      renderCandidateDetail();
    }
  }

  function showCommand(payload) {
    if (!payload || typeof payload.equivalent_command !== "string") return;
    byId("equivalent-command").textContent = payload.equivalent_command;
    byId("command-panel").hidden = false;
  }

  async function mutateRun(action, successKey) {
    const runId = state.selectedRunId;
    if (!runId || (action === "resume" && byId("resume-run-button").disabled)) return;
    await withPending(async () => {
      const payload = await api(`/api/runs/${encodeURIComponent(runId)}/${action}`, { method: "POST", body: {} });
      showCommand(payload);
      if (payload.job_id) {
        state.jobIds.add(payload.job_id);
        showFeedback(t("jobQueued"));
        scheduleJobPoll();
      } else {
        showFeedback(t(successKey));
        await loadRuns();
      }
    });
  }

  async function decideResearch(action) {
    const plan = state.detail?.research_progress?.pending_plan;
    const runId = state.selectedRunId;
    const generation = state.runGeneration;
    if (!runId || !plan || state.detail.run.run_id !== runId
        || byId(action + "-research-button").disabled) return;
    await withPending(async () => {
      state.submittedResearch = {
        planId: plan.plan_id, status: action === "approve" ? "approved" : "declined"
      };
      let failure;
      try {
        const payload = await api(apiPaths.runs + "/" + encodeURIComponent(runId) + apiPaths.researchDecision, {
          method: "POST", body: { action, plan_id: plan.plan_id }
        });
        if (isCurrentRunRequest(runId, generation)) showCommand(payload);
      } catch (error) {
        failure = error;
      }
      // A lost response may still mean the decision was saved. Re-read before enabling actions.
      if (!isCurrentRunRequest(runId, generation)) return;
      await refreshRunDetail(runId);
      if (state.selectedRunId !== runId || state.detailError) return;
      const current = state.detail?.research_progress?.pending_plan;
      const decision = researchDecision();
      if (current && current.plan_id !== plan.plan_id) {
        showFeedback(t("researchChanged"), true);
      } else if (decision?.error) {
        showFeedback(decision.message, true);
      } else if (failure && !decision) {
        throw failure;
      } else if (current != null) {
        showFeedback(t("researchUnconfirmed"), true);
      }
    });
  }

  async function decideCandidate(action) {
    const candidate = selectedCandidate();
    if (!candidate || !state.selectedRunId || state.candidateRefreshError || state.detailError) return;
    const reason = byId("candidate-reason").value.trim();
    if (!reason) {
      showFeedback(t("reasonRequired"), true);
      byId("candidate-reason").focus();
      return;
    }
    const body = { reason };
    if (action === "approve") {
      body.category = byId("candidate-category").value.trim();
      body.contribution = byId("candidate-contribution").value.trim();
      const tags = byId("candidate-tags").value
        .split(",")
        .map((tag) => tag.trim())
        .filter(Boolean);
      if (!body.category || !body.contribution) {
        showFeedback(t("approvalFieldsRequired"), true);
        return;
      }
      if (tags.length === 0) {
        showFeedback(t("tagsRequired"), true);
        byId("candidate-tags").focus();
        return;
      }
      body.tags = tags;
    }
    const runId = state.selectedRunId;
    const runGeneration = state.runGeneration;
    await withPending(async () => {
      const path = `/api/runs/${encodeURIComponent(runId)}/candidates/${encodeURIComponent(candidate.candidate_id)}/${action}`;
      const payload = await api(path, { method: "POST", body });
      if (!isCurrentRunRequest(runId, runGeneration)) return;
      showCommand(payload);
      showFeedback(t("mutationSucceeded"));
      await refreshRunDetail(runId);
    });
  }

  async function decideEvidence(action) {
    const claim = selectedClaim();
    const runId = state.selectedRunId;
    if (!claim || !runId || state.view !== "evidence" || evidenceBusy() || !atEvidenceGate()
        || !evidenceOptions(claim).actions.has(action)) return;
    const reason = byId("evidence-decision-reason").value.trim();
    if (!reason) {
      showFeedback(t("reasonRequired"), true);
      byId("evidence-decision-reason").focus();
      return;
    }
    const body = { claim_id: claim.claim_id, action, reason };
    const fingerprints = verificationResults(claim)
      .filter((item) => item.blocking).map((item) => item.fingerprint);
    if (fingerprints.every(Boolean)) body.verification_fingerprints = fingerprints;
    else if (claim.verification_fingerprints?.length) body.verification_fingerprints = claim.verification_fingerprints;
    await submitEvidence(runId, "evidence-decision", body, "evidenceDecisionSaved");
  }

  async function importEvidencePdf(event) {
    event.preventDefault();
    const runId = state.selectedRunId;
    const form = byId("pdf-import-form");
    const citationKey = byId("pdf-import-citation").value;
    const pdfPath = byId("pdf-import-path").value.trim();
    if (!runId || !citationKey || !pdfPath || form.hidden || !selectedClaim()
        || state.view !== "evidence" || evidenceBusy() || !atEvidenceGate()) return;
    state.importingPdf = true;
    try {
      await submitEvidence(runId, "import-pdf", { citation_key: citationKey, pdf_path: pdfPath }, "pdfImported");
    } finally {
      state.importingPdf = false;
      renderCandidateDetail();
    }
  }

  async function submitEvidence(runId, endpoint, body, successKey) {
    await withPending(async () => {
      try {
        const payload = await api(`/api/runs/${encodeURIComponent(runId)}/${endpoint}`, { method: "POST", body });
        showCommand(payload);
        showFeedback(t(successKey));
        resetClaimForm();
      } finally {
        // A rejected fingerprint or lost response can also mean the gate has changed.
        await refreshRunDetail(runId);
      }
    });
  }

  async function exportRun() {
    const runId = state.selectedRunId;
    if (!runId) return;
    await withPending(async () => {
      const payload = await api(
        `/api/runs/${encodeURIComponent(runId)}/export`,
        { method: "POST", body: { include_pdfs: true } }
      );
      showCommand(payload);
      showFeedback(`${t("exportReady")} ${payload.output_path || ""}`);
      downloadRunArtifact("audit");
    });
  }

  function downloadRunArtifact(kind) {
    const runId = state.selectedRunId;
    if (!runId || !["survey", "audit"].includes(kind)) return;
    const link = document.createElement("a");
    link.href = `/api/runs/${encodeURIComponent(runId)}/download/${kind}`;
    link.hidden = true;
    document.body.append(link);
    link.click();
    link.remove();
  }

  function previewSurvey() {
    const outputs = state.detail && state.detail.outputs;
    if (!outputs || !outputs.survey_available) return;
    byId("survey-preview").textContent = outputs.survey_markdown || "";
    openDialog("survey-preview-dialog");
  }

  function newRunError(message, field) {
    const error = byId("new-run-error");
    error.textContent = message;
    error.hidden = !message;
    if (field) field.focus();
  }

  function updateNewRunControls() {
    const memory = byId("new-run-profile").value === "memory";
    const discover = byId("new-run-discover").checked;
    const mode = byId("new-run-research-mode");
    const supplemental = discover && mode.value !== "off";
    byId("research-settings").hidden = !discover;
    mode.disabled = !discover;
    byId("research-limits").hidden = !supplemental;
    byId("research-limits").disabled = !supplemental;
    const preview = Boolean(state.planPreview);
    const busy = Boolean(state.planRequest) || state.pending;
    const fullText = byId("new-run-full-text").checked;
    const verification = byId("new-run-verification-mode");
    byId("verification-settings").hidden = !fullText;
    verification.disabled = !fullText || busy;
    if (!fullText) verification.value = "deterministic";
    const ocr = byId("new-run-ocr");
    ocr.disabled = !fullText || busy;
    if (!fullText) ocr.checked = false;
    byId("ocr-settings").hidden = !ocr.checked;
    byId("new-run-ocr-language").disabled = !ocr.checked || busy;
    byId("new-run-corpus").required = !discover || (memory && !supplemental);
    byId("corpus-hint").hidden = memory && !supplemental;
    byId("corpus-hint").textContent = t(discover ? "discoveryOnly" : "corpusRequired");
    byId("legacy-queries").hidden = !memory || preview;
    byId("new-run-queries").disabled = !discover || !memory || preview;
    byId("new-run-max-results").disabled = !discover;
    document.querySelectorAll('input[name="providers"]').forEach((input) => {
      input.disabled = !discover;
    });
    byId("plan-preview").hidden = !preview;
    const approval = byId("plan-approved");
    approval.required = preview;
    const button = byId("preview-plan-button");
    button.hidden = preview;
    button.disabled = busy;
    button.classList.toggle("primary", !memory);
    button.textContent = t(state.planRequest ? "generatingPlan" : "previewPlan");
    const start = byId("start-run-button");
    start.hidden = !memory && !preview;
    start.disabled = busy || (preview ? !approval.checked : !memory);
  }

  function discardPlan() {
    state.planRequest = null;
    state.planPreview = null;
    byId("plan-context").textContent = "";
    byId("plan-fields").replaceChildren();
    byId("plan-approved").checked = false;
    newRunError("");
    updateNewRunControls();
  }

  function openNewRunDialog() {
    byId("new-run-form").reset();
    byId("new-run-corpus").value = config.defaultCorpusPath || "";
    discardPlan();
    openDialog("new-run-dialog");
    byId("new-run-dialog").scrollTop = 0;
  }

  function renderPlanEditor(plan) {
    byId("plan-context").textContent = t("profile_" + plan.profile) + " · " + plan.topic;
    const fields = byId("plan-fields");
    fields.replaceChildren();
    for (const key of planFields) {
      const group = document.createElement("div");
      group.className = "plan-" + key;
      const label = document.createElement("label");
      label.textContent = t(key);
      const input = document.createElement("textarea");
      input.id = "plan-" + key.replaceAll("_", "-");
      label.htmlFor = input.id;
      input.className = "field";
      input.required = true;
      input.rows = Math.max(2, Math.min(8, plan[key].length));
      input.value = plan[key].join("\n");
      group.append(label, input);
      if (key === "sections" || key === "queries") {
        const hint = document.createElement("p");
        hint.className = "field-hint";
        hint.id = input.id + "-hint";
        input.setAttribute("aria-describedby", hint.id);
        input.readOnly = key === "sections" && plan.profile === "memory";
        hint.textContent = key === "queries" ? t("planQueries")
          : t(input.readOnly ? "fixedSections" : "planSections");
        group.append(hint);
      }
      fields.append(group);
    }
  }

  async function previewPlan() {
    if (state.planRequest || state.pending) return;
    const topic = byId("new-run-topic").value.trim();
    const profile = byId("new-run-profile").value;
    if (!topic || Array.from(topic).length > 250) {
      newRunError(t("planTopic"), byId("new-run-topic"));
      return;
    }
    const request = { topic, profile };
    state.planRequest = request;
    newRunError("");
    updateNewRunControls();
    try {
      const plan = await api(apiPaths.plan, { method: "POST", body: request });
      if (state.planRequest !== request) return;
      if (plan?.version !== 1 || plan.topic !== topic || plan.profile !== profile
          || !planFields.every((key) => Array.isArray(plan[key]) && plan[key].length
            && plan[key].every((value) => typeof value === "string" && value.trim()))) {
        newRunError(t("invalid_json"));
        return;
      }
      const overrides = queryLines("new-run-queries");
      if (profile === "memory" && overrides.length) plan.queries = overrides;
      state.planPreview = plan;
      renderPlanEditor(plan);
    } catch (error) {
      if (state.planRequest === request) newRunError(errorMessage(error));
    } finally {
      if (state.planRequest === request) {
        state.planRequest = null;
        updateNewRunControls();
        if (state.planPreview) {
          byId("plan-heading").focus({ preventScroll: true });
          byId("plan-preview").scrollIntoView({ block: "start" });
        }
      }
    }
  }

  function approvedPlan() {
    const plan = { ...state.planPreview };
    if (!byId("plan-approved").checked || plan.topic !== byId("new-run-topic").value.trim()
        || plan.profile !== byId("new-run-profile").value) {
      newRunError(t("planRequired"));
      return null;
    }
    for (const key of planFields) {
      const input = byId("plan-" + key.replaceAll("_", "-"));
      const items = input.value.split("\n").map((line) => line.trim()).filter(Boolean);
      if (!items.length) {
        newRunError(t("planEmpty"), input);
        return null;
      }
      if (key === "queries" && (items.length > 8 || items.some((q) => Array.from(q).length > 300))) {
        newRunError(t("planQueries"), input);
        return null;
      }
      if (key === "sections" && (items.length < 3 || items.length > 16
          || items[0] !== "Abstract" || items.at(-1) !== "References"
          || new Set(items.map((title) => title.toLowerCase())).size !== items.length
          || items.some((title) => title.includes("#") || Array.from(title).length > 120))) {
        newRunError(t("planSections"), input);
        return null;
      }
      plan[key] = items;
    }
    return plan;
  }

  async function startRun(event) {
    event.preventDefault();
    if (state.pending || state.planRequest) return;
    const memory = byId("new-run-profile").value === "memory";
    if (!memory && !state.planPreview) {
      await previewPlan();
      return;
    }
    const plan = state.planPreview && approvedPlan();
    if (state.planPreview && !plan) return;
    const corpus = byId("new-run-corpus");
    if (corpus.required && !corpus.value.trim()) {
      newRunError(t("corpusRequired"), corpus);
      return;
    }
    const discover = byId("new-run-discover").checked;
    const providers = selectedProviders("providers");
    if (discover && providers.length === 0) {
      newRunError(t("providerRequired"));
      return;
    }
    const queries = plan ? [] : queryLines("new-run-queries");
    if (queries.length > 8 || queries.some((query) => query.length > 300)) {
      newRunError(t("queryRequired"), byId("new-run-queries"));
      return;
    }
    newRunError("");
    const body = {
      topic: plan ? plan.topic : byId("new-run-topic").value,
      corpus_path: corpus.value.trim(),
      discover,
      full_text: byId("new-run-full-text").checked,
      providers,
      max_results: Number(byId("new-run-max-results").value),
      ...(plan ? { research_plan: plan, plan_approved: true } : { queries })
    };
    if (body.full_text) body.verification_mode = byId("new-run-verification-mode").value;
    if (body.full_text && byId("new-run-ocr").checked) {
      body.ocr = true;
      body.ocr_language = byId("new-run-ocr-language").value;
    }
    const mode = byId("new-run-research-mode").value;
    if (discover && mode !== "off") {
      const budget = { mode };
      for (const input of byId("research-limits").elements) {
        const cost = input.name === "max_cost_usd";
        const value = input.valueAsNumber;
        if (cost && input.value === "" && !input.validity.badInput) {
          budget.max_cost_usd = null;
        } else if (!input.validity.valid || !Number.isFinite(value)
            || (cost ? value <= 0 : !Number.isInteger(value))) {
          newRunError(t(cost ? "invalidCost" : "invalid_request"), input);
          return;
        } else {
          budget[input.name] = value;
        }
      }
      body.research_budget = budget;
    }
    await withPending(async () => {
      const payload = await api("/api/runs", { method: "POST", body });
      showCommand(payload);
      state.jobIds.add(payload.job_id);
      state.startJobs.set(payload.job_id, {
        topic: body.topic,
        submittedAtMs: Date.now(),
        selectionVersion: state.manualSelectionVersion,
        autoSelected: false,
        resultRunId: payload.run_id || null
      });
      showFeedback(t("jobQueued"));
      closeDialog("new-run-dialog");
      await refreshStartJobRuns(payload.job_id);
      scheduleJobPoll();
    });
  }

  function selectedProviders(name) {
    return Array.from(document.querySelectorAll(`input[name="${name}"]:checked`))
      .map((input) => input.value);
  }

  function queryLines(id) {
    const queries = byId(id).value
      .split(/\r?\n/)
      .map((query) => query.trim().replace(/\s+/g, " "))
      .filter(Boolean);
    return Array.from(new Set(queries));
  }

  function openRetryDiscoveryDialog() {
    if (!canRetryDiscovery()) return;
    const summary = discoverySummary();
    const latest = summary.latest_attempt || {};
    const preferred = new Set(
      (latest.failed_providers && latest.failed_providers.length)
        ? latest.failed_providers
        : (latest.providers || [])
    );
    document.querySelectorAll('input[name="retry-providers"]').forEach((input) => {
      input.checked = preferred.size ? preferred.has(input.value) : input.checked;
    });
    byId("retry-max-results").value = String(latest.max_results || 10);
    const queries = (latest.query_texts && latest.query_texts.length)
      ? latest.query_texts
      : (summary.suggested_queries || []);
    byId("retry-queries").value = queries.join("\n");
    openDialog("retry-discovery-dialog");
  }

  async function retryDiscovery(event) {
    event.preventDefault();
    if (!canRetryDiscovery()) return;
    const providers = selectedProviders("retry-providers");
    const queries = queryLines("retry-queries");
    if (!providers.length) {
      showFeedback(t("providerRequired"), true);
      return;
    }
    if (queries.length > 8 || queries.some((query) => query.length > 300)) {
      showFeedback(t("queryRequired"), true);
      return;
    }
    const runId = state.selectedRunId;
    if (!runId) return;
    await withPending(async () => {
      const payload = await api(
        `/api/runs/${encodeURIComponent(runId)}${apiPaths.retryDiscovery}`,
        {
          method: "POST",
          body: {
            providers,
            max_results: Number(byId("retry-max-results").value),
            queries
          }
        }
      );
      showCommand(payload);
      state.jobIds.add(payload.job_id);
      showFeedback(t("discoveryRetryQueued"));
      closeDialog("retry-discovery-dialog");
      scheduleJobPoll();
      await refreshRunDetail(runId);
    });
  }

  function renderDeleteRunDialog() {
    const target = state.deleteTarget;
    if (!target) return;
    byId("delete-run-topic").textContent = target.topic;
    byId("delete-run-id").textContent = target.run_id;
    byId("delete-run-status").textContent = t(target.status || "unknown");
    byId("confirm-delete-run-button").disabled = state.deletingRun;
  }

  function openDeleteRunDialog() {
    const run = state.detail && state.detail.run;
    if (!run || state.pending || state.deletingRun || !deletableRunStatuses.has(run.status)) return;
    state.deleteTarget = {
      run_id: run.run_id,
      topic: run.topic,
      status: run.status
    };
    renderDeleteRunDialog();
    openDialog("delete-run-dialog");
    byId("delete-run-close-button").focus();
  }

  function dismissDeleteRunDialog({ restoreFocus = true } = {}) {
    state.suppressDeleteFocusRestore = !restoreFocus;
    closeDialog("delete-run-dialog");
    state.deleteTarget = null;
    if (restoreFocus) byId("delete-run-button").focus();
  }

  function focusPostDeleteTarget() {
    const deleteButton = byId("delete-run-button");
    if (!deleteButton.disabled) {
      deleteButton.focus();
      return;
    }
    const selectedRunButton = document.querySelector('.run-button.selected:not([aria-disabled="true"])');
    if (selectedRunButton) {
      selectedRunButton.focus();
      return;
    }
    if (state.runs.length === 0) {
      byId("empty-new-run-button").focus();
      return;
    }
    byId("new-run-button").focus();
  }

  function isDeleteConflict(error) {
    return error instanceof APIError
      && [
        "run_not_deletable",
        "run_deletion_conflict",
        "run_busy",
        "run_deletion_busy",
        "not_found"
      ].includes(error.code);
  }

  async function deleteRun() {
    const target = state.deleteTarget;
    if (!target || state.deletingRun) return;
    const runId = target.run_id;
    state.deletingRun = true;
    byId("confirm-delete-run-button").disabled = true;
    updateActions();
    let focusAfterFinalization = false;
    try {
      const payload = await api(`/api/runs/${encodeURIComponent(runId)}`, { method: "DELETE" });
      showCommand(payload);
      dismissDeleteRunDialog({ restoreFocus: false });
      beginRunSelection(null);
      await loadRuns({ preserveSelection: false, force: true });
      const feedbackKey = payload.cleanup_pending ? "deleteCleanupPending" : "runDeleted";
      showFeedback(t(feedbackKey), false, {
        persistent: true,
        warning: payload.cleanup_pending
      });
      focusAfterFinalization = true;
    } catch (error) {
      if (isDeleteConflict(error)) {
        dismissDeleteRunDialog({ restoreFocus: false });
        await loadRuns({ preserveSelection: true, force: true });
        focusAfterFinalization = true;
      }
      showFeedback(errorMessage(error), true);
    } finally {
      state.deletingRun = false;
      updateActions();
      renderDeleteRunDialog();
      if (focusAfterFinalization) focusPostDeleteTarget();
    }
  }

  function scheduleJobPoll(delay = 900) {
    clearTimeout(state.jobTimer);
    if (state.stopped || state.jobIds.size === 0) return;
    state.jobTimer = setTimeout(pollJobs, delay);
  }

  async function pollJobs() {
    if (state.pollingJobs || state.stopped) return;
    state.pollingJobs = true;
    let completed = false;
    try {
      for (const jobId of Array.from(state.jobIds)) {
        const job = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
        showCommand(job);
        if (job.kind === "start" && ["queued", "running"].includes(job.status)) {
          if (!state.startJobs.has(jobId)) {
            state.startJobs.set(jobId, {
              topic: "",
              submittedAtMs: Date.now(),
              selectionVersion: state.manualSelectionVersion,
              autoSelected: true,
              resultRunId: null
            });
          }
          await refreshStartJobRuns(jobId);
        }
        if (job.status === "running") showFeedback(t("jobRunning"), false, { background: true });
        if (terminalJobStatuses.has(job.status)) {
          // Resume, retry and externally observed jobs only refresh the current selection.
          const maySelectResult = job.kind === "start" && canAutoSelectStartJob(state.startJobs.get(jobId));
          state.jobIds.delete(jobId);
          state.startJobs.delete(jobId);
          completed = true;
          showFeedback(
            job.status === "succeeded" ? t("jobSucceeded") : t("jobFailed"),
            job.status === "failed",
            { background: true }
          );
          if (maySelectResult && job.result && job.result.run_id) {
            beginRunSelection(job.result.run_id);
          }
        }
      }
      if (completed) await loadRuns();
    } catch (error) {
      showFeedback(errorMessage(error), true, { background: true });
    } finally {
      state.pollingJobs = false;
      scheduleJobPoll(state.streamConnected ? 10000 : 1200);
    }
  }

  function scheduleRunPoll() {
    clearTimeout(state.runTimer);
    const run = state.detail && state.detail.run;
    if (state.stopped || !run || (!state.detailError && !state.candidateRefreshError && !pollableRunStatuses.has(run.status))) return;
    state.runTimer = setTimeout(async () => {
      if (!state.activeRunRequests.has(state.runGeneration)) {
        await loadRunDetail(run.run_id, state.runGeneration, { quiet: true });
      }
      else scheduleRunPoll();
    }, state.streamConnected && !state.candidateRefreshError ? 15000 : 2500);
  }

  async function openEvents() {
    if (!state.selectedRunId) return;
    const list = byId("events-list");
    list.replaceChildren();
    list.textContent = t("loadingEvents");
    openDialog("events-dialog");
    try {
      const events = await api(`/api/runs/${encodeURIComponent(state.selectedRunId)}/events`);
      list.replaceChildren();
      if (!events.length) {
        list.textContent = t("eventsEmpty");
        return;
      }
      events.forEach((event) => {
        const item = document.createElement("article");
        item.className = "event-item";
        const title = document.createElement("strong");
        title.textContent = event.event_type;
        const meta = document.createElement("span");
        meta.textContent = [event.stage, safeDate(event.created_at)].filter(Boolean).join(" · ");
        const payload = document.createElement("code");
        payload.textContent = JSON.stringify(event.payload);
        item.append(title, meta, payload);
        list.append(item);
      });
    } catch (error) {
      list.textContent = errorMessage(error);
    }
  }

  function openDialog(id) {
    const dialog = byId(id);
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
  }

  function closeDialog(id) {
    const dialog = byId(id);
    if (typeof dialog.close === "function") dialog.close();
    else dialog.removeAttribute("open");
  }

  function bindPdfEvents() {
    const textOnly = byId("evidence-text-only");
    textOnly.addEventListener("change", renderCandidateDetail);
    byId("pdf-close").addEventListener("click", () => {
      textOnly.checked = true;
      clearPdf();
      byId("evidence-claim-title").focus();
    });
    byId("pdf-source").addEventListener("change", (event) => selectPdfSource(event.target.selectedIndex));
    byId("pdf-prev").addEventListener("click", () => loadPdfPage(state.pdf.number - 1));
    byId("pdf-next").addEventListener("click", () => loadPdfPage(state.pdf.number + 1));
    byId("pdf-retry").addEventListener("click", () => loadPdfPage(state.pdf.number));
    const field = byId("pdf-page");
    field.addEventListener("keydown", (event) => {
      if (event.key === "Enter") field.blur();
    });
    field.addEventListener("change", () => {
      if (!state.pdf) return;
      if (field.validity.valid && field.value && field.valueAsNumber !== state.pdf.number) {
        loadPdfPage(field.valueAsNumber);
      } else {
        field.value = state.pdf.number;
      }
    });
    for (const [id, delta] of [["pdf-zoom-out", -25], ["pdf-zoom-in", 25], ["pdf-fit", 0]]) {
      byId(id).addEventListener("click", () => {
        state.pdf.zoom = delta ? state.pdf.zoom + delta : 100;
        renderPdfControls();
        positionPdf();
      });
    }
  }

  function bindEvents() {
    bindPdfEvents();
    const tabs = Array.from(document.querySelectorAll(".view-tabs [role=tab]"));
    tabs.forEach((tab, index) => {
      tab.addEventListener("click", () => selectView(tab));
      tab.addEventListener("keydown", (event) => {
        const next = {
          Home: 0, End: tabs.length - 1, ArrowRight: (index + 1) % tabs.length,
          ArrowLeft: (index + tabs.length - 1) % tabs.length
        }[event.key];
        if (!Number.isInteger(next)) return;
        event.preventDefault();
        selectView(tabs[next]);
      });
    });
    byId("language-toggle").addEventListener("click", () => {
      const language = state.language === "zh-CN" ? "en" : "zh-CN";
      try { localStorage.setItem("literature-review-language", language); } catch (_) {}
      applyLanguage(language);
    });
    byId("new-run-button").addEventListener("click", openNewRunDialog);
    byId("empty-new-run-button").addEventListener("click", openNewRunDialog);
    byId("events-button").addEventListener("click", openEvents);
    byId("preview-run-button").addEventListener("click", previewSurvey);
    byId("download-survey-button").addEventListener("click", () => downloadRunArtifact("survey"));
    byId("export-run-button").addEventListener("click", exportRun);
    byId("resume-run-button").addEventListener("click", () => mutateRun("resume", "jobQueued"));
    byId("approve-research-button").addEventListener("click", () => decideResearch("approve"));
    byId("decline-research-button").addEventListener("click", () => decideResearch("decline"));
    byId("retry-discovery-button").addEventListener("click", openRetryDiscoveryDialog);
    byId("cancel-run-button").addEventListener("click", () => mutateRun("cancel", "runCancelled"));
    byId("delete-run-button").addEventListener("click", openDeleteRunDialog);
    byId("delete-run-close-button").addEventListener("click", () => dismissDeleteRunDialog());
    byId("confirm-delete-run-button").addEventListener("click", deleteRun);
    byId("delete-run-dialog").addEventListener("close", () => {
      state.deleteTarget = null;
      if (!state.suppressDeleteFocusRestore) byId("delete-run-button").focus();
      state.suppressDeleteFocusRestore = false;
    });
    byId("close-discovery-button").addEventListener("click", () => mutateRun("close-discovery", "discoveryClosed"));
    byId("retry-load-button").addEventListener("click", () => loadRuns({ preserveSelection: false }));
    byId("new-run-form").addEventListener("submit", startRun);
    byId("new-run-dialog").addEventListener("close", discardPlan);
    byId("preview-plan-button").addEventListener("click", previewPlan);
    byId("discard-plan-button").addEventListener("click", () => {
      discardPlan();
      byId("preview-plan-button").focus();
    });
    byId("new-run-profile").addEventListener("change", (event) => {
      byId("new-run-corpus").value = event.target.value === "memory" ? config.defaultCorpusPath || "" : "";
      byId("new-run-queries").value = "";
      discardPlan();
    });
    byId("new-run-form").addEventListener("input", (event) => {
      if (event.target.id === "new-run-topic") {
        discardPlan();
        return;
      }
      newRunError("");
      if (event.target.id !== "plan-approved") byId("plan-approved").checked = false;
      updateNewRunControls();
    });
    byId("retry-discovery-form").addEventListener("submit", retryDiscovery);
    byId("approval-form").addEventListener("submit", (event) => {
      event.preventDefault();
      decideCandidate("approve");
    });
    byId("evidence-decision-form").addEventListener("submit", (event) => {
      event.preventDefault();
      decideEvidence("require_revision");
    });
    byId("accept-risk-button").addEventListener("click", () => decideEvidence("accept_risk"));
    byId("request-search-button").addEventListener("click", () => decideEvidence("request_search"));
    byId("acknowledge-conflict-button").addEventListener("click", () => decideEvidence("acknowledge_conflict"));
    byId("evidence-filter").addEventListener("change", (event) => {
      state.evidenceFilter = event.target.value;
      renderEvidence();
      if (!byId("evidence-body").querySelector(".selected")) {
        state.selectedClaimId = null;
        resetClaimForm();
        renderCandidateDetail();
      }
    });
    byId("back-to-claims").addEventListener("click", () => {
      (byId("evidence-body").querySelector(".selected") || byId("evidence-filter")).focus();
    });
    byId("pdf-import-citation").addEventListener("change", (event) => {
      byId("pdf-import-form").dataset.citationKey = event.target.value;
      byId("pdf-import-path").value = "";
    });
    byId("pdf-import-form").addEventListener("submit", importEvidencePdf);
    byId("defer-button").addEventListener("click", () => decideCandidate("defer"));
    byId("reject-button").addEventListener("click", () => decideCandidate("reject"));
    byId("candidate-filters").addEventListener("click", (event) => {
      const button = event.target.closest("[data-filter]");
      if (!button || button.disabled || !state.selectedRunId) return;
      state.filter = button.dataset.filter;
      state.selectedCandidateId = null;
      state.candidates = [];
      resetCandidateForm();
      renderCandidates();
      renderCandidateDetail();
      loadCandidates(state.selectedRunId, state.filter, state.runGeneration);
    });
    document.querySelectorAll("[data-close-dialog]").forEach((button) => {
      button.addEventListener("click", () => closeDialog(button.dataset.closeDialog));
    });
    window.addEventListener("pagehide", (event) => {
      state.stopped = true;
      state.runGeneration += 1;
      state.runReloadGeneration += 1;
      if (event.persisted) state.pdf?.request?.abort();
      else clearPdf();
      clearTimeout(state.jobTimer);
      clearTimeout(state.runTimer);
      clearTimeout(state.streamRefreshTimer);
      state.eventStream?.close();
      state.eventStream = null;
      state.streamConnected = false;
    });
    window.addEventListener("pageshow", (event) => {
      if (!event.persisted || !state.stopped) return;
      state.stopped = false;
      renderStreamState();
      connectEventStream();
      loadRuns({ force: true, fallbackToFirst: !state.selectedRunId });
      recoverActiveJobs();
    });
  }

  async function initialize() {
    byId("database-path").textContent = config.databasePath || "";
    byId("artifact-root").textContent = config.artifactRoot || "";
    renderProviderOptions();
    bindEvents();
    applyLanguage(state.language);
    await loadRuns({ preserveSelection: true, fallbackToFirst: true });
    await recoverActiveJobs();
    connectEventStream();
  }

  initialize();
})();
