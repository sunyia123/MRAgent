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


def test_formal_mragent_runtime_rebinds_imported_embedding_provider(monkeypatch):
    from llm import embeddings

    monkeypatch.setattr(baseline_module, "_configure_siliconflow", lambda: None)
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "test-key")
    monkeypatch.setattr(embeddings, "EMBED_API_KEY", None)
    monkeypatch.setattr(embeddings, "EMBED_BASE_URL", "https://old.invalid/v1")
    monkeypatch.setattr(embeddings, "EMBED_MODEL", "text-embedding-3-large")

    _configure_runtime("upstream_user_only")

    assert embeddings.EMBED_API_KEY == "test-key"
    assert embeddings.EMBED_BASE_URL == "https://api.siliconflow.cn/v1"
    assert embeddings.EMBED_MODEL == baseline_module.EMBEDDING_MODEL_ID
    assert baseline_module.os.environ["OPENAI_API_KEY"] == "test-key"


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
