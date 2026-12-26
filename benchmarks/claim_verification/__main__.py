"""Print the offline verification report as JSON."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .runner import run_benchmark


def compare(report: dict, path: Path) -> dict:
    if not path.is_file() or path.stat().st_size > 1_000_000:
        raise ValueError("baseline must be a local JSON file of at most 1 MB")
    baseline = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(baseline, dict) or any(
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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="compare with a previous JSON report")
    args = parser.parse_args(argv)
    try:
        report = run_benchmark()
        if args.baseline is not None:
            report["delta_vs_baseline"] = compare(report, args.baseline)
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
