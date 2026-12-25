from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from src.literature_review.config import AgentRuntimeConfig
from src.literature_review.corpus import load_papers
from src.literature_review.plugins import AgentFactory, build_agent_factory
from src.literature_review.profiles import ReviewProfile

if TYPE_CHECKING:
    from src.literature_review.workflow.agent_checkpoints import AgentCheckpoints


class Orchestrator:
    """Coordinates the full multi-agent survey workflow."""

    def __init__(
        self,
        corpus_path: Path,
        output_dir: Path,
        runtime_config: AgentRuntimeConfig | None = None,
        run_id: str | None = None,
        api_client: Any | None = None,
        agent_factory: AgentFactory | None = None,
        initial_review_feedback: dict[str, Any] | None = None,
        event_callback: Callable[[str, dict[str, Any]], None] | None = None,
        defer_evaluation: bool = False,
        *,
        review_profile: ReviewProfile | None = None,
        checkpoint_dir: Path | None = None,
        checkpoint_context: dict[str, Any] | None = None,
        assess_research: Callable[..., dict | None] | None = None,
    ) -> None:
        self.corpus_path = corpus_path
        self.output_dir = output_dir
        self.runtime_config = runtime_config or AgentRuntimeConfig.from_env()
        self.run_id = run_id
        self.api_client = api_client
        self.agent_factory = agent_factory or build_agent_factory()
        self.initial_review_feedback = initial_review_feedback
        self.event_callback = event_callback
        self.defer_evaluation = defer_evaluation
        self.review_profile = review_profile
        self.checkpoint_dir = checkpoint_dir
        self.checkpoint_context = checkpoint_context
        self.assess_research = assess_research
        self._agent_types: dict[str, str] = {}

        def create(role: str) -> Any:
            agent = self.agent_factory.create(role, self.runtime_config, api_client)
            if review_profile is not None:
                agent.review_profile = review_profile
            cls = type(agent)
            self._agent_types[role] = f"{cls.__module__}.{cls.__qualname__}"
            return agent

        self.search_agent = create("search")
        self.writer_agent = create("writer")
        self.reviewer_agent = create("reviewer")
        self.domain_expert_agent = create("domain_expert")
        self.structure_mentor_agent = create("structure_mentor")
        self.review_synthesizer_agent = create("review_synthesizer")
        self.polish_agent = create("polish")
        self.final_verification_reviewer = create("final_verification")
        self.evaluation_reflection_agent = create("evaluation_reflection")

    def _checkpoints(self, max_revision_loops: int) -> AgentCheckpoints:
        # workflow.__init__ also imports the drafting handler and Orchestrator.
        from src.literature_review.workflow.agent_checkpoints import AgentCheckpoints

        context = {}
        if self.checkpoint_dir is not None:
            context = {
                "run_id": self.run_id,
                "workflow": self.checkpoint_context,
                "runtime": self.runtime_config.public_dict(),
                "plugins": self.agent_factory.manifest(),
                "agent_types": self._agent_types,
                "profile": self.review_profile.fingerprint if self.review_profile else None,
                "max_revision_loops": max_revision_loops,
                "defer_evaluation": self.defer_evaluation,
            }
        return AgentCheckpoints(self.checkpoint_dir, context, self._emit)

    def run(self, max_revision_loops: int = 2) -> dict[str, Any]:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        intermediate_dir = self.output_dir / "intermediate"
        intermediate_dir.mkdir(parents=True, exist_ok=True)
        for stale_draft in intermediate_dir.glob("writer_draft_v*.md"):
            stale_draft.unlink()

        papers = load_papers(self.corpus_path)
        self._write_json(
            self.output_dir / "runtime_config.json", self.runtime_config.public_dict()
        )
        checkpoints = self._checkpoints(max_revision_loops)
        call = checkpoints.call
        search_report = call("search", 1, self.search_agent.run, papers)
        self._write_json(intermediate_dir / "search_report.json", search_report)
        self._write_json(self.output_dir / "search_report.json", search_report)
        self._emit("search", {"records_included": search_report["records_included"]})

        draft = ""
        review_report: dict[str, Any] = {}
        revision_log = []
        review_feedback: dict[str, Any] | None = self.initial_review_feedback
        # Panel revisions do not resolve the earlier PDF review.
        evidence_feedback = {}
        if review_feedback and review_feedback.get("issues"):
            evidence_feedback = {
                key: review_feedback[key] for key in ("issues", "instruction")
                if key in review_feedback
            }
        previous_draft: str | None = None
        for iteration in range(1, max_revision_loops + 2):
            draft = call(
                "writer", iteration, self._run_writer, search_report, review_feedback
            )
            (intermediate_dir / f"writer_draft_v{iteration}.md").write_text(
                draft,
                encoding="utf-8",
            )
            iteration_dir = intermediate_dir / "iterations" / f"iteration_{iteration:03d}"
            iteration_dir.mkdir(parents=True, exist_ok=True)
            (iteration_dir / "writer_draft.md").write_text(draft, encoding="utf-8")
            self._emit("writer", {"iteration": iteration})

            citation_audit = call(
                "reviewer", iteration, self.reviewer_agent.review, draft, papers
            )
            self._write_json(iteration_dir / "citation_audit.json", citation_audit)
            domain_review = call(
                "domain_expert",
                iteration,
                self.domain_expert_agent.review,
                draft,
                papers,
                search_report,
            )
            self._write_json(iteration_dir / "domain_review.json", domain_review)
            structure_review = call(
                "structure_mentor", iteration, self.structure_mentor_agent.review, draft
            )
            self._write_json(iteration_dir / "structure_review.json", structure_review)
            revision_plan = call(
                "review_synthesizer",
                iteration,
                self._synthesize,
                [citation_audit, domain_review, structure_review],
            )
            self._write_json(iteration_dir / "revision_plan.json", revision_plan)

            self._write_json(intermediate_dir / "citation_audit.json", citation_audit)
            self._write_json(intermediate_dir / "domain_review.json", domain_review)
            self._write_json(
                intermediate_dir / "structure_review.json", structure_review
            )
            self._write_json(intermediate_dir / "revision_plan.json", revision_plan)
            self._emit(
                "expert_review_panel",
                {"iteration": iteration, "status": revision_plan["status"]},
            )

            review_report = {
                "agent": "Expert Review Panel",
                "status": revision_plan["status"],
                "expert_panel": {
                    "citation_audit": citation_audit,
                    "domain_review": domain_review,
                    "structure_review": structure_review,
                },
                "revision_plan": revision_plan,
                "unknown_citations": citation_audit["unknown_citations"],
                "missing_citations": citation_audit["missing_citations"],
                "unsupported_claims": citation_audit["unsupported_claims"],
                "missing_sections": citation_audit["missing_sections"],
            }
            revision_log.append(
                {
                    "iteration": iteration,
                    "status": review_report["status"],
                    "unknown_citations": review_report["unknown_citations"],
                    "missing_citation_count": len(
                        review_report["missing_citations"]
                    ),
                    "unsupported_claim_count": len(review_report["unsupported_claims"]),
                    "missing_sections": review_report["missing_sections"],
                    "blocking_agents": revision_plan["blocking_agents"],
                }
            )
            # Suspend before polishing. Never turn a failed citation check into acceptance.
            if self.assess_research and citation_audit["status"] == "accepted":
                proposal = self.assess_research(papers, draft, review_report)
                if proposal:
                    self._write_json(self.output_dir / "review_report.json", review_report)
                    return {"status": "research_proposed", "proposal": proposal}
                writing = [gap["area"] for gap in review_report.get("research_gaps", [])
                           if gap["kind"] == "writing"]
                if writing and iteration <= max_revision_loops and review_report["status"] == "accepted":
                    review_feedback = {
                        **review_report, **evidence_feedback,
                        "revision_plan": {**revision_plan, "must_fix": writing},
                    }
                    revision_log[-1]["writing_gaps"] = writing
                    self._emit("revision_requested", {"iteration": iteration, "reason": "writing_gaps"})
                    continue
            if review_report["status"] == "accepted":
                self._emit("review_accepted", {"iteration": iteration})
                break
            if previous_draft is not None and draft == previous_draft:
                review_report["revision_stalled"] = True
                revision_log[-1]["revision_stalled"] = True
                self._emit("revision_stalled", {"iteration": iteration})
                break
            previous_draft = draft
            review_feedback = {**review_report, **evidence_feedback}
            self._emit("revision_requested", {"iteration": iteration})

        (intermediate_dir / "writer_draft.md").write_text(draft, encoding="utf-8")
        self._write_json(self.output_dir / "review_report.json", review_report)
        writer_iteration_count = len(revision_log)
        self._write_json(
            self.output_dir / "revision_log.json",
            {
                "writer_iteration_count": writer_iteration_count,
                "writer_revision_count": max(0, writer_iteration_count - 1),
                "iterations": revision_log,
            },
        )

        if review_report["status"] == "accepted":
            final = call("polish", writer_iteration_count, self.polish_agent.run, draft)
            self._emit("polish", {})
        else:
            final = draft

        def verify(markdown: str) -> dict[str, Any]:
            return call(
                "final_verification",
                writer_iteration_count,
                self.final_verification_reviewer.review,
                draft,
                markdown,
                papers,
            )

        polish_verification = verify(final)
        if polish_verification["status"] != "accepted":
            final = draft
            final_verification = verify(final)
            final_verification["final_action"] = (
                "polish_output_rejected; accepted draft retained"
            )
            final_verification["rejected_polish_verification"] = polish_verification
        else:
            final_verification = polish_verification
            final_verification["final_action"] = "polish_output_accepted"
        status = final_verification["status"]
        if status == "accepted":
            status = review_report["status"]
        if status != "accepted":
            checkpoints.invalidate_rejected_chain()
        self._emit(
            "final_verification",
            {
                "status": final_verification["status"],
                "final_action": final_verification["final_action"],
            },
        )

        self._write_json(
            self.output_dir / "final_verification.json", final_verification
        )
        if not self.defer_evaluation:
            evaluation_report = call(
                "evaluation_reflection",
                writer_iteration_count,
                self.evaluation_reflection_agent.evaluate,
                search_report,
                review_report,
                final_verification,
                revision_log,
            )
            self._write_json(
                self.output_dir / "evaluation_report.json",
                evaluation_report,
            )
            self._emit("evaluation_reflection", {})
            (self.output_dir / "reflection_log.md").write_text(
                self.evaluation_reflection_agent.to_markdown(evaluation_report),
                encoding="utf-8",
            )
        (self.output_dir / "survey.md").write_text(final, encoding="utf-8")

        result = {
            "status": status,
            "survey": str(self.output_dir / "survey.md"),
            "review_report": str(self.output_dir / "review_report.json"),
            "final_verification": str(self.output_dir / "final_verification.json"),
        }
        if not self.defer_evaluation:
            result["evaluation_report"] = str(
                self.output_dir / "evaluation_report.json"
            )
        if self.run_id is not None:
            result["run_id"] = self.run_id
        return result

    def _write_json(self, path: Path, data: dict[str, Any]) -> None:
        path.write_text(json.dumps(data, ensure_ascii=True, indent=2), encoding="utf-8")

    def _emit(self, stage: str, payload: dict[str, Any]) -> None:
        if self.event_callback is not None:
            self.event_callback(stage, payload)

    def _synthesize(self, reviews: list[dict[str, Any]]) -> dict[str, Any]:
        # Capture mandatory findings before handing the panel to the plugin.
        blockers = []
        required = []
        roles = ("reviewer", "domain_expert", "structure_mentor")
        for role, review in zip(roles, reviews, strict=True):
            if review.get("status") == "revise":
                name = review.get("agent") or role
                blockers.append(name)
                required.extend(
                    f"{name}: {item}" for item in review.get("recommendations", [])
                )

        plan = self.review_synthesizer_agent.synthesize(reviews)
        if not blockers:
            return plan
        return {
            **plan,
            "status": "revise",
            "blocking_agents": list(dict.fromkeys([*blockers, *plan.get("blocking_agents", [])])),
            "must_fix": list(dict.fromkeys([*required, *plan.get("must_fix", [])])),
        }

    def _run_writer(
        self,
        search_report: dict[str, Any],
        review_feedback: dict[str, Any] | None,
    ) -> str:
        signature = inspect.signature(self.writer_agent.run)
        if "review_feedback" in signature.parameters:
            return self.writer_agent.run(search_report, review_feedback=review_feedback)
        return self.writer_agent.run(search_report)


__all__ = ["Orchestrator"]
