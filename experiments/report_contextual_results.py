from __future__ import annotations

import argparse
from pathlib import Path

from experience_control.reporting.api_cost import write_api_cost_report
from experience_control.reporting.formal_delivery import (
    formal_cost_roots,
    write_formal_paper_reports,
)
from experiments.scientific_common import ROOT


def scientific_report_roots(commit: str) -> tuple[tuple[str, Path], ...]:
    return formal_cost_roots(commit)


def write_live_api_cost_report(commit: str) -> Path:
    return write_api_cost_report(
        roots=scientific_report_roots(commit),
        report_path=ROOT / "reports" / "live" / "API成本与缓存命中.md",
    )


def write_reports(commit: str) -> None:
    write_formal_paper_reports(commit)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    write_reports(args.commit)


if __name__ == "__main__":
    main()
