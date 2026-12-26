from __future__ import annotations

import re
from typing import Any

from src.literature_review.api import APIResponseError, load_prompt
from src.literature_review.base import RuntimeAwareAgent
from src.literature_review.citations import CITATION_PATTERN, citation_keys
from src.literature_review.corpus import (
    PROJECT_TITLE,
    citation_label,
    first_author_last_name,
)
from src.literature_review.search import topic_terms

__all__ = ["PolishAgent", "WriterAgent"]

_CITATION_PATTERN = CITATION_PATTERN


class WriterAgent(RuntimeAwareAgent):
    """Composes a survey draft from the Search Agent handoff."""

    def run(
        self,
        search_report: dict[str, Any],
        review_feedback: dict[str, Any] | None = None,
    ) -> str:
        grouped = search_report["grouped_papers"]
        all_papers = [paper for papers in grouped.values() for paper in papers]
        self._fallback_papers = all_papers
        if self.backend_note() == "api":
            return self._run_api(search_report, all_papers, review_feedback)
        if self.review_profile is not None and self.review_profile.profile != "memory":
            return self._profile_draft(grouped, review_feedback)

        mechanism_papers = grouped.get("memory mechanism", [])
        evaluation_papers = grouped.get("memory evaluation", [])
        reliability_papers = grouped.get("memory reliability", [])
        multi_agent_papers = grouped.get("multi-agent and embodied memory", [])
        orchestration_papers = grouped.get("multi-agent orchestration", [])

        sections = [
            f"# {PROJECT_TITLE}",
            "",
            "## Abstract",
            (
                "LLM agents become useful over long horizons only when they can preserve, "
                "organize, retrieve, and revise information beyond a single context window. "
                "This survey reviews memory-augmented LLM agents through three linked "
                "questions: what memory mechanisms are used, how they are evaluated, and "
                "what reliability risks appear when memory is deployed in multi-agent "
                "systems. The reviewed literature suggests that agent memory is best "
                "understood as a write-manage-read control loop rather than a passive "
                "database. Retrieval stores, reflection buffers, hierarchical virtual "
                "context, skill libraries, and learned or rule-based forgetting policies "
                "offer complementary benefits. However, the same mechanisms that improve "
                "continuity can also preserve mistakes, replay stale experience, and spread "
                "incorrect facts across agents. For multi-agent literature-review systems, "
                "the safest design is therefore not maximum memory, but verified memory: "
                "shared artifacts should carry citation keys, source URLs, confidence "
                "labels, and reviewer decisions."
            ),
            "",
            "## 1. Introduction",
            (
                "A stateless language model can answer a prompt, but an agent must act "
                "across time. It observes new information, chooses actions, receives "
                "feedback, and should avoid repeating old mistakes. Memory is the component "
                "that connects these episodes. Recent surveys frame memory as a core "
                "capability for autonomous LLM agents, not as a convenience feature "
                f"({self._cite_any(mechanism_papers, 'du2026memory')}; "
                f"{self._cite_any(mechanism_papers, 'zhang2024survey')}). "
                "The problem is especially visible in multi-agent systems: one agent may "
                "retrieve papers, another writes, and another checks claims. Unless their "
                "intermediate artifacts are persistent and verifiable, later agents inherit "
                "untraceable claims."
            ),
            "",
            "The research question guiding this survey is: **How do memory mechanisms improve "
            "the reliability, continuity, and coordination of LLM-based multi-agent systems?**",
            "",
            "## 2. Methodology",
            (
                "This survey uses a corpus-first narrative review method. The Search Agent "
                "starts from a verified set of papers stored in `data/papers.json`, where "
                "each record contains a citation key, bibliographic metadata, URL, topic "
                "category, and contribution note. The inclusion criteria are deliberately "
                "narrow: a paper must address memory mechanisms, memory evaluation, memory "
                "management, or memory-dependent behavior in LLM agents. General LLM papers "
                "are excluded unless they directly inform agent memory design. The Writer "
                "Agent then organizes the evidence by mechanism family rather than by "
                "chronology, because the goal is to compare design choices that a builder "
                "of a multi-agent system must make."
            ),
            (
                "The method is not a full systematic review. It does not claim exhaustive "
                "coverage of every paper on agent memory, and it does not perform meta-analysis. "
                "Instead, it prioritizes traceability and reproducibility. Every cited claim "
                "must be tied to a citation key in the corpus, and the final reference list is "
                "generated from that corpus. This makes the survey suitable for the course "
                "project: the system demonstrates automated research, drafting, review, and "
                "polish while keeping citation hallucination inspectable."
            ),
            "",
            "## 3. Taxonomy of Agent Memory",
            (
                "The literature converges on three useful axes. First, memory differs by "
                "temporal scope: short-term context, episodic traces, long-term user or task "
                "facts, and procedural skills. Second, memory differs by representation: raw "
                "conversation logs, summarized facts, vector embeddings, structured files, "
                "or executable code. Third, memory differs by control policy: always write, "
                "selectively write, consolidate, forget, or retrieve conditionally. "
                f"{self._cite_any(mechanism_papers, 'packer2023memgpt')} models memory as "
                "a virtual context hierarchy, while "
                f"{self._cite_any(mechanism_papers, 'zhong2023memorybank')} emphasizes "
                "long-term personal memory and forgetting-inspired updates. "
                f"{self._cite_any(mechanism_papers, 'xu2025amem')} adds a more dynamic "
                "view in which memories are indexed, linked, and evolved as an organized "
                "knowledge network."
            ),
            (
                "A fourth axis is ownership. In a single-agent assistant, memory often belongs "
                "to one user-agent relationship. In a multi-agent system, memory can be private "
                "to an agent, shared across a team, or published as a reviewed artifact. Private "
                "memory helps specialization: a Search Agent remembers query expansions and "
                "screening rules, while a Reviewer Agent remembers citation-risk patterns. Shared "
                "memory supports coordination, but it also raises the danger of contaminating all "
                "agents with one mistaken record. Reviewed memory is slower, but safer: only "
                "claims that pass verification become part of the common workspace."
            ),
            "",
            self._paper_table(all_papers),
            "",
            "## 3.1 Approved Evidence by Category",
            "",
            *self._dynamic_evidence_sections(grouped),
            "### Mechanism Comparison",
            "",
            "| Mechanism family | Typical representation | Main strength | Main risk | Best fit in this project |",
            "|---|---|---|---|---|",
            "| Retrieval-augmented store | chunks, summaries, embeddings | broad factual recall | irrelevant or stale retrieval | Search Agent paper notes |",
            "| Reflective memory | verbal lessons and episode summaries | learns from feedback without fine-tuning | self-reinforced mistakes | Reviewer feedback loop |",
            "| Hierarchical virtual context | active context plus archival memory | handles long tasks under context limits | wrong paging decisions | long paper and notes management |",
            "| Procedural memory | executable skills or reusable routines | transfers successful behavior | brittle routines under distribution shift | citation-check and drafting routines |",
            "| Managed forgetting | deletion, consolidation, or decay policy | controls memory growth and noise | deleting useful rare evidence | corpus pruning and source updates |",
            "| Agentic memory network | linked notes, tags, and evolving relations | adapts memory organization over time | harder auditability if links are opaque | paper relation memory |",
            "| Memory operating system | governed memory resources and lifecycle controls | traceability and cross-context governance | infrastructure complexity | provenance and deletion policies |",
            "",
            "## 4. Mechanism Families",
            "",
            "### 4.1 Retrieval-Augmented Memory Stores",
            (
                "The most common pattern stores past interactions or extracted facts in an "
                "external database and retrieves relevant items at inference time. This "
                "pattern is simple, modular, and compatible with existing RAG systems. Its "
                "weakness is that similarity is not the same as usefulness: a retrieved "
                "memory can be outdated, misleading, or over-specific."
            ),
            (
                "For literature review agents, retrieval memory should not store unstructured "
                "snippets alone. A useful record should include title, authors, year, URL, "
                "abstract-level contribution, tags, and a local citation key. This shifts the "
                "memory unit from a vague text chunk to an inspectable research object. The "
                "Search Agent in this project follows that pattern by writing structured JSON "
                "rather than handing the Writer Agent a loose note dump."
            ),
            (
                f"{self._cite_any(mechanism_papers, 'chhikara2025mem0')} is useful here "
                "because it treats long-term conversational memory as a production problem: "
                "the system must extract, consolidate, and retrieve salient information while "
                "controlling latency and token cost. For a literature-review agent, the same "
                "principle applies to paper notes: storing everything is less useful than "
                "preserving compact, retrievable, source-grounded facts."
            ),
            "",
            "### 4.2 Reflective and Episodic Memory",
            (
                "Reflection-based agents convert feedback into verbal lessons. "
                f"{self._cite_any(mechanism_papers, 'shinn2023reflexion')} stores reflections "
                "in an episodic buffer so later trials can reuse lessons without weight "
                "updates. In social simulations, "
                f"{self._cite_any(multi_agent_papers, 'park2023generative')} combines "
                "observation, reflection, and planning so agents can form higher-level "
                "memories that affect future behavior. These systems show that memory is "
                "not merely recall; it is also abstraction."
            ),
            (
                "The key design issue is when reflection should be trusted. A reflection is "
                "not automatically true; it is an interpretation of an episode. In this project, "
                "Reviewer feedback is treated as higher-trust reflective memory because it is "
                "grounded in explicit checks: unknown citation keys, missing sections, and "
                "unsupported claims. By contrast, a Writer Agent's self-summary would be lower "
                "trust unless the Reviewer accepts it."
            ),
            "",
            "### 4.3 Hierarchical Virtual Context",
            (
                "Long-context models reduce pressure on external memory, but they do not "
                "remove the need to manage attention. "
                f"{self._cite_any(mechanism_papers, 'packer2023memgpt')} draws an operating "
                "system analogy: limited context acts like fast memory, while archival "
                "storage acts like slower memory. The agent must decide what to page into "
                "the active context and what to keep outside it. This pattern is valuable "
                "for literature-review agents because full papers, notes, and citation "
                "audit trails cannot all fit in every prompt."
            ),
            (
                "The operating-system analogy is especially useful for multi-agent systems. "
                "Agents should not all receive the same oversized context. The Search Agent "
                "needs bibliographic records; the Writer Agent needs screened contributions; "
                "the Reviewer Agent needs the draft plus source keys; the Polish Agent needs "
                "only the accepted draft and a rule forbidding new claims. Hierarchical memory "
                "therefore supports role-specific context rather than maximal context."
            ),
            "",
            "### 4.4 Procedural and Skill Memory",
            (
                "Some agents remember not only facts, but procedures. "
                f"{self._cite_any(multi_agent_papers, 'wang2023voyager')} uses an expanding "
                "skill library of executable code, allowing the agent to reuse successful "
                "behaviors in new Minecraft worlds. For research systems, the analogous "
                "memory is a library of search strategies, screening rules, citation-check "
                "routines, and reviewer rubrics."
            ),
            (
                "Procedural memory matters because a literature review is a repeated workflow, "
                "not a single answer. The same system can be reused for another topic by replacing "
                "the corpus and keeping the orchestration logic. This is why the project separates "
                "`data/`, `prompts/`, `src/`, and `outputs/`: the memory of how to conduct the "
                "review is encoded in prompts and code, while the memory of what was reviewed is "
                "stored in the corpus and intermediate artifacts."
            ),
            "",
            "### 4.5 Memory Management and Forgetting",
            (
                "A naive memory system grows forever. The reliability literature shows why that "
                "is dangerous: old records may be similar enough to retrieve but wrong for the "
                "current task. "
                f"{self._cite_any(reliability_papers, 'xiong2025memory')} emphasizes that "
                "addition and deletion policies shape long-term agent behavior. For survey "
                "generation, this implies that memory management should include source aging, "
                "duplicate detection, correction logs, and explicit removal of failed citations. "
                "Forgetting is not the opposite of intelligence; it is part of maintaining a "
                "usable evidence base."
            ),
            "",
            "### 4.6 Dynamic Organization and Memory Governance",
            (
                f"{self._cite_any(mechanism_papers, 'xu2025amem')} pushes memory beyond "
                "flat storage by organizing notes through dynamic indexing, linking, and "
                "memory evolution. This is important for research agents because papers are "
                "not isolated facts: they relate through shared benchmarks, mechanisms, risks, "
                "and evaluation assumptions. "
                f"{self._cite_any(reliability_papers, 'li2025memos')} complements this view "
                "by treating memory as an operational resource that needs lifecycle governance, "
                "traceable access, and controllable migration across memory types."
            ),
            "",
            "## 5. Evaluation",
            (
                "Evaluation has moved from simple recall toward long-horizon interaction. "
                f"{self._cite_any(evaluation_papers, 'maharana2024locomo')} evaluates "
                "very long-term conversational memory across sessions. "
                f"{self._cite_any(evaluation_papers, 'wu2024longmemeval')} tests information "
                "extraction, multi-session reasoning, temporal reasoning, knowledge updates, "
                "and abstention. Newer work such as "
                f"{self._cite_any(evaluation_papers, 'hu2025memoryagentbench')}, "
                f"{self._cite_any(evaluation_papers, 'shutova2026structmemeval')} and "
                f"{self._cite_any(evaluation_papers, 'wu2026longmemevalv2')} shifts the "
                "focus toward structured memory and environment-specific experience. The "
                "trend is clear: a good memory system should retrieve compact evidence, "
                "track time, update stale facts, and know when memory is insufficient."
            ),
            (
                "Five evaluation abilities are especially relevant for multi-agent literature "
                "review. The first is factual recall: can the system recover the correct paper "
                "for a claim? The second is temporal reasoning: can it distinguish older mechanisms "
                "from newer benchmarks and avoid calling a 2023 method a response to a 2026 paper? "
                "The third is update handling: can it replace a weak or stale memory with a better "
                "one? The fourth is abstention: can it refuse to cite a source that is not in the "
                "verified corpus? The fifth is structural organization: can it store memory in a "
                "form that downstream agents can consume? Benchmarks such as LongMemEval and "
                "MemoryAgentBench are useful because they test memory as a working capability "
                "rather than as decorative context."
            ),
            "",
            "| Evaluation dimension | What it checks | Project proxy |",
            "|---|---|---|",
            "| Citation recall | whether cited papers exist in memory | Reviewer `unknown_citations` list |",
            "| Temporal consistency | whether claims respect publication order | corpus year fields |",
            "| Update handling | whether corrections can replace draft claims | Reviewer-Writer loop |",
            "| Abstention | whether unsupported claims are blocked | citation-key restriction |",
            "| Structural memory | whether handoffs are machine-readable | JSON intermediate artifacts |",
            "",
            "## 6. Reliability Risks",
            (
                "Memory can make agents more reliable, but it can also make errors durable. "
                f"{self._cite_any(reliability_papers, 'xiong2025memory')} reports an "
                "experience-following property: agents often produce outputs similar to "
                "retrieved experience records. This creates two risks for multi-agent "
                "systems. First, an incorrect memory can be reused by multiple downstream "
                "agents. Second, outdated experience can be replayed in a new context where "
                "it no longer applies. A literature-review system must therefore treat "
                "memory writes as evidence-bearing operations, not as casual notes."
            ),
            (
                "The most serious failure mode is not an isolated hallucination; it is a "
                "hallucination that becomes memory. Once a false reference enters a shared "
                "workspace, the Writer may cite it, the Polish Agent may make it sound more "
                "credible, and future runs may treat it as precedent. This is why the Reviewer "
                "Agent is positioned before polishing. Polishing improves fluency, but fluency "
                "can hide weak evidence. Verification must happen before stylistic improvement."
            ),
            (
                "Another risk is memory monoculture. If every agent reads the same memory without "
                "role-specific filtering, the system becomes efficient but brittle. A better design "
                "keeps separate views: Search sees broad candidate sources, Writer sees screened "
                "notes, Reviewer sees citations and claims, and Polish sees only accepted prose. "
                "The agents coordinate through shared artifacts, but they do not all share the same "
                "prompt context."
            ),
            (
                f"{self._cite_any(orchestration_papers, 'hong2023metagpt')} is relevant even "
                "though it is not a memory paper, because it identifies cascading hallucinations "
                "as a multi-agent collaboration problem and argues for SOP-style workflows. This "
                "supports the design choice in this project: shared memory should be coupled with "
                "role specialization, explicit handoffs, and review gates."
            ),
            "",
            "## 7. Implications for Multi-Agent Literature Review Systems",
            (
                "The reviewed evidence supports a design in which each agent has a narrow "
                "role and all communication occurs through structured artifacts. The Search "
                "Agent writes a verified corpus with citation keys and URLs. The Writer "
                "Agent may cite only those keys. The Reviewer Agent parses the draft, checks "
                "that every citation key exists, and rejects unknown references. The Polish "
                "Agent can improve language but cannot introduce new claims or references. "
                "This division turns memory into a shared blackboard with provenance. It "
                "also creates a natural feedback loop: if the Reviewer finds an unsupported "
                "claim, the Writer must either cite a verified source or remove the claim."
            ),
            (
                "Human-in-the-loop checkpoints should be placed where judgment matters most. "
                "The first checkpoint is topic scoping: a human chooses the research direction "
                "and decides that agent memory is narrower and more feasible than agentic RL. "
                "The second checkpoint is seed-corpus approval: a human confirms that the core "
                "papers are on-topic. The third checkpoint occurs when Reviewer flags a citation "
                "risk; a human can decide whether to remove a claim, add a source, or rewrite the "
                "argument. The fourth checkpoint is final acceptance, where a human evaluates "
                "whether the generated survey satisfies the course assignment rather than only "
                "passing automatic checks."
            ),
            (
                "This design makes the system automated by default but not irresponsible. The "
                "agents perform repetitive operations: grouping papers, drafting, checking keys, "
                "and cleaning prose. Humans intervene at high-impact decisions: scope, source "
                "trust, unresolved evidence conflicts, and final submission. In practice, this "
                "division is more credible than claiming full autonomy, because literature review "
                "requires both mechanical traceability and scholarly judgment."
            ),
            "",
            "## 8. Open Problems",
            (
                "Open problems include learned forgetting, contradiction handling across "
                "agents, privacy governance for user memory, multimodal memory, and the "
                "interaction between reinforcement learning and memory policies. RL is best "
                "positioned here as a future direction: it may help agents learn when to "
                "write, retrieve, or delete memories, but current course-project scope is "
                "better served by deterministic verification and traceable artifacts."
            ),
            (
                "A second open problem is evaluating memory in collaborative settings. Most "
                "benchmarks measure whether one assistant remembers facts across sessions. A "
                "multi-agent benchmark should ask whether a team remembers the right things at "
                "the right abstraction level: raw evidence for Search, claims for Writer, audit "
                "rules for Reviewer, and style constraints for Polish. A third problem is privacy. "
                "If agent memory stores user preferences, paper notes, or unpublished drafts, the "
                "system needs deletion, access control, and provenance policies."
            ),
            "",
            "## 9. Conclusion",
            (
                "Memory is the bridge between one-shot prompting and durable agency. The "
                "strongest systems combine multiple memory forms: retrieval for facts, "
                "reflection for lessons, hierarchy for context management, and procedural "
                "libraries for reusable actions. For multi-agent systems, the central design "
                "principle is provenance. A memory that cannot be traced should not be used "
                "as evidence. A memory that can be traced, reviewed, and revised becomes a "
                "coordination layer for reliable collaborative agents."
            ),
            "",
            "## AI Disclosure",
            (
                "This survey was produced by a local multi-agent literature review pipeline. "
                "The pipeline used AI-assisted drafting logic, structured source memory, automatic "
                "citation-key checking, and human topic selection. All references in the final "
                "survey are drawn from `data/papers.json`; unknown citation keys are rejected by "
                "the Reviewer Agent."
            ),
            "",
            "## References",
            *self._references(all_papers),
        ]
        draft = "\n".join(sections) + "\n"
        return self._apply_evidence_feedback(draft, review_feedback)

    def _profile_draft(
        self,
        grouped: dict[str, list[dict[str, Any]]],
        feedback: dict[str, Any] | None,
    ) -> str:
        profile = self.review_profile
        assert profile is not None
        grouped = {name: grouped[name] for name in sorted(grouped) if grouped[name]}
        papers = [paper for group in grouped.values() for paper in group]
        headings = profile.sections[1:-1]
        sections: dict[str, list[str]] = {heading: [] for heading in headings}

        def place(pattern: str, fallback: str) -> str:
            return next((h for h in headings if re.search(pattern, h, re.I)), fallback)

        intro = place(r"\b(introduction|background|scope|questions?)\b", headings[0])
        methods = place(r"\b(method\w*|selection|protocol)\b", intro)
        evidence = place(r"\b(taxonomy|evidence|themes?|results?|findings)\b", headings[0])
        comparison = place(r"\b(compar\w*|synthesis|discussion)\b", headings[-1])
        limits = place(r"\b(limit\w*|gaps?|caveats?)\b", headings[-1])
        future = place(r"\b(future|outlook|directions?|conclusion\w*)\b", headings[-1])

        if papers:
            examples = [group[0] for group in grouped.values()]
            abstract = (
                "This review maps the scope of the approved literature. "
                + _source_overview(examples[:3])
                + " The synthesis concerns what the studies examine, not a ranking of outcomes."
            )
        else:
            abstract = "No approved sources were supplied. The research questions remain open."

        unresolved = []
        for question in profile.questions:
            sections[intro].append(f"**Research question:** {question}")
            matches = [p for p in papers if _relevance(question, p)]
            if not matches:
                unresolved.append(question)
            elif len(matches) < len(papers):
                sections[intro].append(_source_overview(matches[:3]))
        sections[methods].append(
            "This narrative review groups the approved records by category and compares "
            "their contribution notes. The following criteria define the intended scope, "
            "not a record of an exhaustive search."
        )
        sections[methods].extend(f"**Include:** {item}" for item in profile.inclusion_criteria)
        sections[methods].extend(f"**Exclude:** {item}" for item in profile.exclusion_criteria)
        sections[methods].extend(f"**Review criterion:** {item}" for item in profile.rubric)

        # Prefer a topical heading over the catch-all evidence section when available.
        topical = [
            h for h in headings
            if not re.search(
                r"\b(introduction|methodology|comparative analysis|limitations|future directions)\b",
                h, re.I,
            )
        ]
        for paper in papers:
            destination = max(topical, key=lambda h: _relevance(h, paper), default=evidence)
            if not _relevance(destination, paper):
                destination = evidence
            sections[destination].append(_contribution(paper))
        sections[comparison].extend(_comparisons(grouped))
        if len(papers) > 1:
            sections[comparison].append(
                "These contrasts describe the scope of the records. A shared topic "
                "does not establish that the studies measure the same outcome."
            )
        sections[limits].append(
            "The contribution notes alone cannot establish comparative effectiveness. "
            "Differences in study settings and outcome definitions need checking in "
            "the original sources before any ranking or pooled estimate."
        )
        if (feedback or {}).get("research_stop_reason") and any(
            gap.get("kind") == "evidence" for gap in feedback.get("research_gaps", [])
        ):
            sections[limits].append(
                "Some planned questions remain open after the search. The approved corpus "
                "does not establish that evidence outside this review is absent."
            )
        if unresolved:
            sections[limits].append(
                "No matching terms appear in the source descriptions for the following "
                "questions. This gap in the metadata does not imply a gap in the literature."
            )
            sections[limits].extend(f"**Research question:** {q}" for q in unresolved)
        sections[future].append(
            "A follow-up review should check each question against the original methods "
            "and results, recording comparable outcomes and unresolved discrepancies."
        )
        plan = (feedback or {}).get("revision_plan", feedback or {})
        if plan.get("must_fix"):
            # Give a reviewer a source-by-source cross-check, never quote a request as evidence.
            requests = " ".join(str(item) for item in plan["must_fix"])
            matches = [p for p in papers if _relevance(requests, p)]
            for paper in matches or papers:
                if paper.get("tags"):
                    tags = ", ".join(paper["tags"])
                    sections[comparison].append(
                        f"Tags for *{paper['title']}*: {tags} [{paper['citation_key']}]."
                    )

        blocks = [f"# {profile.topic}", "## Abstract", abstract]
        for heading, paragraphs in sections.items():
            if not paragraphs:
                matches = [p for p in papers if _relevance(heading, p)]
                if matches:
                    paragraphs.append(_source_overview(matches))
                else:
                    paragraphs.append("No direct match in the supplied records; this question remains open.")
            blocks.extend([f"## {heading}", *paragraphs])
        body = _revise_body("\n\n".join(blocks), feedback)
        references = self._references(papers) or ["No approved sources."]
        return body + "\n\n## References\n" + "\n".join(references) + "\n"

    @staticmethod
    def _apply_evidence_feedback(
        draft: str,
        review_feedback: dict[str, Any] | None,
    ) -> str:
        if not isinstance(review_feedback, dict):
            return draft
        issues = review_feedback.get("issues", [])
        issues = list(issues) if isinstance(issues, list) else []
        for unsupported in review_feedback.get("unsupported_claims", []):
            if isinstance(unsupported, dict):
                issues.append({"claim": unsupported.get("sentence")})
        for missing in review_feedback.get("missing_citations", []):
            if isinstance(missing, dict):
                issues.append({"claim": missing.get("sentence")})
        revised = draft
        table_keys: set[str] = set()
        for issue in issues:
            if not isinstance(issue, dict):
                continue
            claim = issue.get("claim")
            if isinstance(claim, str) and claim.strip() and claim in revised:
                revised = revised.replace(claim, "")
                continue
            section = str(issue.get("section", ""))
            citation_key = issue.get("citation_key")
            if "table" in section.lower() and isinstance(citation_key, str):
                table_keys.add(citation_key)
        if table_keys:
            revised = "\n".join(
                line
                for line in revised.splitlines()
                if not (
                    line.lstrip().startswith("|")
                    and any(f"[{key}]" in line for key in table_keys)
                )
            ) + "\n"
        revised = re.sub(r"[ \t]{2,}", " ", revised)
        revised = re.sub(r"\n{3,}", "\n\n", revised)
        return revised

    def _run_api(
        self,
        search_report: dict[str, Any],
        all_papers: list[dict[str, Any]],
        review_feedback: dict[str, Any] | None,
    ) -> str:
        citation_allowlist = [paper["citation_key"] for paper in all_papers]
        prompt = load_prompt("writer")
        if self.review_profile is None or self.review_profile.profile == "memory":
            prompt += (
                '\n- Include the headings "## Abstract", "## 7. Implications for Multi-Agent '
                'Literature Review Systems" and "## References".'
            )
        response = self.call_api(
            prompt,
            {
                "search_report": search_report,
                "review_feedback": review_feedback,
                "citation_allowlist": citation_allowlist,
            },
        )
        markdown = _markdown_from_response(response)
        _reject_unknown_citations(
            markdown,
            citation_allowlist,
            code="unknown_citation",
        )
        return markdown

    def _cite_any(self, papers: list[dict[str, Any]], key: str) -> str:
        for paper in papers:
            if paper["citation_key"] == key:
                return citation_label(paper)
        for paper in getattr(self, "_fallback_papers", []):
            if paper["citation_key"] == key:
                return citation_label(paper)
        return f"[MATERIAL GAP: {key}]"

    def _paper_table(self, papers: list[dict[str, Any]]) -> str:
        rows = [
            "### Table 1",
            "Key reviewed sources and their roles in the taxonomy.",
            "",
            "| Source | Category | Contribution |",
            "|---|---|---|",
        ]
        for paper in sorted(
            papers, key=lambda item: (item["year"], item["citation_key"])
        ):
            rows.append(
                f"| {citation_label(paper)} | {paper['category']} | {paper['contribution']} |"
            )
        return "\n".join(rows)

    def _dynamic_evidence_sections(
        self,
        grouped: dict[str, list[dict[str, Any]]],
    ) -> list[str]:
        sections = []
        for category in sorted(grouped):
            sections.extend([f"### {category.title()}", ""])
            for paper in grouped[category]:
                sections.extend(
                    [
                        (
                            f"{citation_label(paper)} contributes evidence to "
                            f"this category by {paper['contribution']}"
                        ),
                        "",
                    ]
                )
        return sections

    def _references(self, papers: list[dict[str, Any]]) -> list[str]:
        refs = []
        for paper in sorted(
            papers, key=lambda item: (first_author_last_name(item), item["year"])
        ):
            author_text = self._format_authors(paper["authors"])
            refs.append(
                f"- [{paper['citation_key']}] {author_text} ({paper['year']}). "
                f"{paper['title']}. *{paper['venue']}*. {paper['url']}"
            )
        return refs

    def _format_authors(self, authors: list[str]) -> str:
        if len(authors) == 1:
            return authors[0]
        if len(authors) == 2:
            return f"{authors[0]}, & {authors[1]}"
        return f"{', '.join(authors[:-1])}, & {authors[-1]}"


def _relevance(text: str, paper: dict[str, Any]) -> int:
    metadata = " ".join([
        paper["title"], paper["category"], paper["contribution"], *paper.get("tags", []),
    ])
    return len(topic_terms(text) & topic_terms(metadata))


def _source_overview(papers: list[dict[str, Any]]) -> str:
    return "Examples: " + "; ".join(
        f"{p['category']} in *{p['title']}* [{p['citation_key']}]" for p in papers
    ) + "."


def _attributed_note(paper: dict[str, Any]) -> str:
    # Keep each sentence of a multi-sentence contribution attached to its key.
    note = " ".join(paper["contribution"].split())
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9*])|(?<=;)\s+|(?<=,)\s+(?=whereas\s)", note)
    return " ".join(
        f"{sentence.rstrip('.,;')} [{paper['citation_key']}]." for sentence in sentences if sentence
    )


def _contribution(paper: dict[str, Any]) -> str:
    attributed = _attributed_note(paper)
    if not attributed:
        return _source_overview([paper])
    return f"**{paper['category']}** in *{paper['title']}*: {attributed}"


def _comparisons(grouped: dict[str, list[dict[str, Any]]]) -> list[str]:
    representatives = [group[0] for group in grouped.values()]
    if len(representatives) == 1:
        representatives = next(iter(grouped.values()))
    if len(representatives) < 2:
        return ["Cross-study comparison deferred pending additional sources."]
    paragraphs = []
    for left, right in zip(representatives, representatives[1:]):
        left_tags, right_tags = set(left.get("tags", [])), set(right.get("tags", []))
        shared = sorted(left_tags & right_tags)
        focus = f"On **{', '.join(shared)}**, " if shared else ""
        left_focus = ", ".join(sorted(left_tags - right_tags)) or left["category"]
        right_focus = ", ".join(sorted(right_tags - left_tags)) or right["category"]
        if left_focus == right_focus:
            if left["contribution"].strip() == right["contribution"].strip():
                paragraphs.append(
                    _source_overview([left, right])
                    + " The contribution notes match verbatim, so they cannot distinguish "
                    "the approaches or establish independent corroboration."
                )
            else:
                paragraphs.append(
                    "Compare the contributions within this category. "
                    f"For *{left['title']}*: {_attributed_note(left)} "
                    f"For *{right['title']}*: {_attributed_note(right)}"
                )
            continue
        paragraphs.append(
            f"{focus}*{left['title']}* [{left['citation_key']}] concerns {left_focus}, "
            f"whereas *{right['title']}* [{right['citation_key']}] concerns {right_focus}."
        )
    return paragraphs


def _revise_body(body: str, feedback: dict[str, Any] | None) -> str:
    if not feedback:
        return body
    # Withdraw the entire affected passage rather than leave a dangling attribution.
    disputed = []
    for field in ("issues", "unsupported_claims", "missing_citations"):
        for issue in feedback.get(field, []):
            if isinstance(issue, dict):
                claim = issue.get("claim") or issue.get("sentence")
                if isinstance(claim, str) and claim.strip():
                    disputed.append(claim.strip())
    return "\n".join(
        "Evidence withheld pending source verification."
        if not line.startswith("#") and any(claim in line for claim in disputed)
        else line
        for line in body.splitlines()
    )


class PolishAgent(RuntimeAwareAgent):
    """Applies final mechanical cleanup without adding new claims."""

    def run(self, markdown: str) -> str:
        if self.backend_note() == "api":
            return self._run_api(markdown)
        markdown = re.sub(r"\n{3,}", "\n\n", markdown)
        if self.review_profile is None or self.review_profile.profile == "memory":
            markdown = markdown.replace("  ", " ")
        return markdown.strip() + "\n"

    def _run_api(self, markdown: str) -> str:
        citation_allowlist = _citation_keys(markdown)
        response = self.call_api(
            load_prompt("polish"),
            {
                "markdown": markdown,
                "citation_allowlist": citation_allowlist,
            },
        )
        polished = _markdown_from_response(response)
        _reject_unknown_citations(
            polished,
            citation_allowlist,
            code="introduced_citation",
        )
        return polished


def _markdown_from_response(response: dict[str, Any]) -> str:
    markdown = response.get("markdown")
    change_summary = response.get("change_summary")
    if not isinstance(markdown, str) or not markdown.strip():
        raise APIResponseError(
            "Model-backed writing agent returned an invalid markdown field.",
            code="invalid_agent_output",
            retryable=False,
        )
    if not isinstance(change_summary, str) or not change_summary.strip():
        raise APIResponseError(
            "Model-backed writing agent returned an invalid change_summary field.",
            code="invalid_agent_output",
            retryable=False,
        )
    return markdown


def _citation_keys(markdown: str) -> list[str]:
    return citation_keys(markdown)


def _reject_unknown_citations(
    markdown: str,
    citation_allowlist: list[str],
    *,
    code: str,
) -> None:
    allowed = set(citation_allowlist)
    unknown = [key for key in _citation_keys(markdown) if key not in allowed]
    if unknown:
        raise APIResponseError(
            "Model-backed writing agent returned citations outside the allowlist.",
            code=code,
            retryable=False,
        )
