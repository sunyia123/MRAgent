from dataclasses import dataclass


PROMPT_VERSIONS = {
    "task_brief": "task-brief-v1",
    "candidate_keys": "candidate-key-markdown-v1",
    "fixed_reader": "fixed-reader-v1",
}


@dataclass(frozen=True)
class ExperienceControlConfig:
    enabled: bool = False
    candidate_k: int = 12
    reader_temperature: float = 0.1
    require_memory_citations: bool = True
