"""Plan preview, explicit consent and corpus selection."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.literature_review.commands.output import _print_json
from src.literature_review.planning import ResearchPlanner, resolve_plan_corpus
from src.literature_review.profiles import ReviewProfile
from src.literature_review.workbench.research_service import EMPTY_SEED


def _default_corpus_path() -> Path:
    return Path(__file__).parents[1] / "resources" / "papers.json"


def _preview_plan(args: argparse.Namespace) -> None:
    plan = ResearchPlanner().plan(args.topic, profile=args.profile).to_dict()
    if args.output is not None:
        with args.output.open("x", encoding="utf-8") as stream:
            _print_json(plan, stream=stream)
    _print_json(plan)


def _approved_plan(args: argparse.Namespace) -> ReviewProfile | None:
    if args.plans is None:
        if args.approve_plan:
            raise ValueError("--approve-plan requires --plan or --plan-json")
        return None
    if len(args.plans) != 1:
        raise ValueError("supply exactly one research plan")
    if not args.approve_plan:
        raise ValueError("--plan or --plan-json requires --approve-plan")
    if args.query:
        raise ValueError("edit queries in the plan instead of using --query")

    source = args.plans[0]
    raw = source.read_text(encoding="utf-8") if isinstance(source, Path) else source
    plan = ReviewProfile.from_dict(json.loads(raw))
    if plan.topic != args.topic.strip():
        raise ValueError("--topic must match the approved plan topic")
    return plan


def _start_corpus(args: argparse.Namespace, plan: ReviewProfile | None) -> Path:
    corpus = args.corpus
    if corpus is None and args.research_mode != "off":
        corpus = EMPTY_SEED
    elif corpus is None and (plan is None or plan.profile == "memory"):
        corpus = _default_corpus_path()
    return resolve_plan_corpus(plan, corpus, args.discover)
