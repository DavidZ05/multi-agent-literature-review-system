# Documentation Map

## Current Documentation

- [`../site/index.md`](../site/index.md): source for the public documentation
  website, with focused guides for setup, workflow, reliability, configuration,
  plugins, security, and releases.
- [`website_design.md`](website_design.md): information architecture, visual
  direction, deployment model, and acceptance criteria for the public site.
- [`../README.md`](../README.md): installation, CLI, Workbench, API, discovery,
  evidence verification, plugins, and troubleshooting.
- [`configuration.md`](configuration.md): deterministic/API modes, per-agent
  profiles, model pricing, provider credentials, and environment loading.
- [Research plans](../site/research-plans.md): profile selection, preview,
  approval, and starting a review without seed papers.
- [Supplemental discovery](../site/supplemental-discovery.md): modes, limits,
  query approval, usage and stop reasons in [v0.9.1](../site/releases/v0.9.1.md).
- [`discovery.md`](discovery.md): candidate approval, initial retries,
  Workbench JSON, supplemental recovery and topic scope.
- [Claim verification](../site/claim-verification.md): Workbench walkthrough
  and [v0.9.2 release notes](../site/releases/v0.9.2.md).
- [Evidence workspace](../site/evidence-workspace.md): source grades, local
  PDF pages, optional Tesseract OCR and [v0.9.3 release notes](../site/releases/v0.9.3.md).
- [`evidence_verification.md`](evidence_verification.md): retrieval, hybrid
  verification, page API, provenance, evidence decisions, PDF replacement
  and audit export.
- [Offline benchmark](../benchmarks/claim_verification/README.md): synthetic
  claim and attribution checks, development and holdout splits, metrics
  and baseline comparison.
- [`workflow_design.md`](workflow_design.md): current workflow semantics,
  failure policy, evidence gate, and audit contract.
- [`plugin_development.md`](plugin_development.md): provider and agent plugin
  contracts.
- [`implementation_plan.md`](implementation_plan.md): implemented capabilities
  and maintained roadmap.
- [`../SECURITY.md`](../SECURITY.md): supported versions, deployment boundary,
  secrets, network behavior, PDFs, plugins, and local-data risks.
- [`../CONTRIBUTING.md`](../CONTRIBUTING.md): development and test workflow.

## Archives

`course-project/` preserves the original assignment-facing submission. It is
useful as project history but does not describe every capability in the current
release.

The root `prompts/` directory contains the original course-facing role
specifications. Runtime API-agent prompts are packaged from
`src/literature_review/prompts/`.
