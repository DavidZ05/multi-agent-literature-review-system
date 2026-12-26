"""Print the offline verification report as JSON."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .runner import SPLITS, run_benchmark


def _delta(report: dict, baseline: dict) -> dict:
    if not isinstance(baseline, dict) or baseline.get("split") != report.get("split") or any(
        baseline.get(k) != report[k] for k in ("format", "dataset_sha256")
    ):
        raise ValueError("baseline format or dataset mismatch")
    previous = baseline.get("metrics")
    if not isinstance(previous, dict) or previous.keys() != report["metrics"].keys():
        raise ValueError("incompatible baseline metrics")

    deltas = {}
    for name, value in report["metrics"].items():
        old = previous[name]
        if old is not None and (type(old) not in (int, float) or not 0 <= old <= 1):
            raise ValueError(f"invalid baseline metric: {name}")
        deltas[name] = None if value is None or old is None else value - old
    return deltas


def _comparisons(report: dict, path: Path) -> tuple[dict, dict]:
    if not path.is_file() or path.stat().st_size > 1_000_000:
        raise ValueError("baseline must be a local JSON file of at most 1 MB")
    baseline = json.loads(path.read_text(encoding="utf-8"))
    overall = _delta(report, baseline)
    current = report.get("splits", {})
    previous = baseline.get("splits", {})
    if not isinstance(previous, dict) or previous.keys() != current.keys():
        raise ValueError("baseline splits mismatch")
    return overall, {key: _delta(summary, previous[key]) for key, summary in current.items()}


def compare(report: dict, path: Path) -> dict:
    return _comparisons(report, path)[0]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=(*SPLITS, "all"), default="all",
                        help="evaluate dev, frozen holdout, or both (default: all)")
    parser.add_argument("--baseline", type=Path, help="compare with a previous JSON report")
    args = parser.parse_args(argv)
    try:
        report = run_benchmark(args.split)
        if args.baseline is not None:
            overall, splits = _comparisons(report, args.baseline)
            report["delta_vs_baseline"] = overall
            for name, delta in splits.items():
                report["splits"][name]["delta_vs_baseline"] = delta
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
