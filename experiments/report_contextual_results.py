from __future__ import annotations

import argparse
from pathlib import Path

from experience_control.reporting.api_cost import write_api_cost_report
from experience_control.reporting.cross_dataset import write_cross_dataset_report
from experiments.scientific_common import ROOT


def write_reports(commit: str) -> None:
    longmemeval = ROOT / "runs" / "scientific" / "longmemeval" / commit / "test440"
    attribution = longmemeval / "relation_attribution"
    locomo = ROOT / "runs" / "scientific" / "locomo" / commit / "test8"
    write_cross_dataset_report(
        longmemeval_root=longmemeval,
        attribution_root=attribution,
        locomo_root=locomo,
        report_path=ROOT / "reports" / "跨数据集消融与结论.md",
    )
    write_api_cost_report(
        roots=(
            ("LongMemEval 经验选择", longmemeval),
            ("LongMemEval 成员关系归因", attribution),
            ("LoCoMo 条件化规则", locomo),
        ),
        report_path=ROOT / "reports" / "live" / "API成本与缓存命中.md",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    write_reports(args.commit)


if __name__ == "__main__":
    main()
