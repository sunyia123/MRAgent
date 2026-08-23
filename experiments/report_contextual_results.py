from __future__ import annotations

import argparse
from pathlib import Path

from experience_control.reporting.api_cost import write_api_cost_report
from experience_control.reporting.cross_dataset import write_cross_dataset_report
from experiments.scientific_common import ROOT


def scientific_report_roots(commit: str) -> tuple[tuple[str, Path], ...]:
    longmemeval = ROOT / "runs" / "scientific" / "longmemeval" / commit
    return (
        ("LongMemEval 开发集经验选择", longmemeval / "dev60"),
        ("LongMemEval 主测试经验选择", longmemeval / "test440"),
        (
            "LongMemEval 成员关系归因",
            ROOT / "runs" / "scientific" / "relation_attribution" / commit,
        ),
        (
            "LoCoMo 开发集条件化规则",
            ROOT / "runs" / "scientific" / "locomo" / commit / "dev2",
        ),
        (
            "LoCoMo 测试集条件化规则",
            ROOT / "runs" / "scientific" / "locomo" / commit / "test8",
        ),
    )


def write_live_api_cost_report(commit: str) -> Path:
    return write_api_cost_report(
        roots=scientific_report_roots(commit),
        report_path=ROOT / "reports" / "live" / "API成本与缓存命中.md",
    )


def write_reports(commit: str) -> None:
    longmemeval = ROOT / "runs" / "scientific" / "longmemeval" / commit / "test440"
    attribution = ROOT / "runs" / "scientific" / "relation_attribution" / commit
    locomo = ROOT / "runs" / "scientific" / "locomo" / commit / "test8"
    write_cross_dataset_report(
        longmemeval_root=longmemeval,
        attribution_root=attribution,
        locomo_root=locomo,
        report_path=ROOT / "reports" / "跨数据集消融与结论.md",
    )
    write_live_api_cost_report(commit)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    write_reports(args.commit)


if __name__ == "__main__":
    main()
