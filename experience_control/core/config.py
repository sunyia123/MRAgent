from dataclasses import dataclass
from typing import Literal


PROMPT_VERSIONS = {
    "task_brief": "task-brief-v1",
    "task_brief_update": "task-brief-update-v1",
    "candidate_keys": "candidate-key-markdown-v1",
    "pointwise_selector": "pointwise-selector-v1",
    "set_conditioned_selector": "set-conditioned-selector-v1",
    "pair_resolver": "pair-resolver-v1",
    "fixed_reader": "fixed-reader-v1",
}


@dataclass(frozen=True)
class ExperienceControlConfig:
    enabled: bool = False
    candidate_k: int = 12
    reader_temperature: float = 0.1
    require_memory_citations: bool = True


SelectionMode = Literal[
    "similarity_topk",
    "pointwise",
    "set_conditioned",
    "pair_aware",
    "call_budget_control",
]


@dataclass(frozen=True)
class SelectionConfig:
    mode: SelectionMode = "set_conditioned"
    similarity_top_k: int = 4
    max_candidates: int = 12
    max_selected_items: int = 4
    max_selected_tokens: int = 2048
    max_model_calls: int = 36
    max_pair_checks: int = 6
    max_parse_retries: int = 2
    selector_temperature: float = 0.1

    def __post_init__(self) -> None:
        positive = {
            "similarity_top_k": self.similarity_top_k,
            "max_candidates": self.max_candidates,
            "max_selected_items": self.max_selected_items,
            "max_selected_tokens": self.max_selected_tokens,
            "max_model_calls": self.max_model_calls,
        }
        for name, value in positive.items():
            if value <= 0:
                raise ValueError(f"{name} must be positive")
        if not 0 <= self.max_pair_checks <= 6:
            raise ValueError("max_pair_checks must be between 0 and 6")
        if not 0 <= self.max_parse_retries <= 2:
            raise ValueError("max_parse_retries must be between 0 and 2")
