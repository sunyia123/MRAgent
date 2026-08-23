from __future__ import annotations

import argparse
from pathlib import Path

from experience_control.reporting.api_cost import write_api_cost_report
from experience_control.reporting.cross_dataset import write_cross_dataset_report
from experiments.scientific_common import (
    ROOT,
    longmemeval_formal_output_root,
    relation_attribution_output_root,
)


def scientific_report_roots(commit: str) -> tuple[tuple[str, Path], ...]:
    return (
        ("LongMemEval 开发集经验选择", longmemeval_formal_output_root(commit, "dev60")),
        ("LongMemEval 主测试经验选择", longmemeval_formal_output_root(commit, "test440")),
        (
            "LongMemEval 成员关系归因",
            relation_attribution_output_root(commit),
        ),
        (
            "LoCoMo 开发集条件化规则",
            ROOT / "runs" / "scientific" / "locomo_conditional_rules" / commit / "development",
        ),
        (
            "LoCoMo 测试集条件化规则",
            ROOT / "runs" / "scientific" / "locomo_conditional_rules" / commit / "main_test",
        ),
        (
            "MRAgent 开发集用户轮次",
            ROOT / "runs" / "scientific" / "mragent_baseline" / commit / "dev60" / "user_only",
        ),
        (
            "MRAgent 开发集完整轮次",
            ROOT / "runs" / "scientific" / "mragent_baseline" / commit / "dev60" / "full",
        ),
    )


def write_live_api_cost_report(commit: str) -> Path:
    return write_api_cost_report(
        roots=scientific_report_roots(commit),
        report_path=ROOT / "reports" / "live" / "API成本与缓存命中.md",
    )


def write_reports(commit: str) -> None:
    longmemeval = longmemeval_formal_output_root(commit, "test440")
    attribution = relation_attribution_output_root(commit)
    locomo = (
        ROOT
        / "runs"
        / "scientific"
        / "locomo_conditional_rules"
        / commit
        / "main_test"
    )
    write_cross_dataset_report(
        longmemeval_root=longmemeval,
        attribution_root=attribution,
        locomo_root=locomo,
        report_path=ROOT / "reports" / "跨数据集方法与消融总结.md",
    )
    write_api_cost_report(
        roots=scientific_report_roots(commit),
        report_path=ROOT / "reports" / "API成本与上下文压缩总结.md",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    write_reports(args.commit)


if __name__ == "__main__":
    main()
