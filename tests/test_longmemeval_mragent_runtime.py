from common import config
import experiments.run_longmemeval_mragent_baseline as baseline_module
from experiments.run_longmemeval_mragent_baseline import (
    _configure_runtime,
    _consecutive_api_failures,
)


def test_formal_mragent_runtime_applies_non_thinking_mode(monkeypatch):
    monkeypatch.setattr(baseline_module, "_configure_siliconflow", lambda: None)
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "test-key")
    for name in (
        "OPENROUTER_URL", "API_KEY", "dataset", "DATASET", "LM_TURN_POLICY",
        "LM_REWRITE_BATCH", "MODEL", "CHOOSE_MODEL", "RE_MODEL", "MODEL_NAME",
        "MODEL_TEMPERATURE", "LLM_DISABLE_THINKING",
    ):
        monkeypatch.setattr(config, name, getattr(config, name))
    config.LLM_DISABLE_THINKING = False

    _configure_runtime("full")

    assert config.LLM_DISABLE_THINKING is True
    assert config.LM_TURN_POLICY == "full"


def test_consecutive_api_failure_counter_resets_after_success(tmp_path):
    usage = tmp_path / "usage.jsonl"
    usage.write_text(
        '\n'.join(
            [
                '{"status":"failed"}',
                '{"status":"succeeded"}',
                '{"status":"failed"}',
                '{"status":"failed"}',
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    assert _consecutive_api_failures(usage) == 2
