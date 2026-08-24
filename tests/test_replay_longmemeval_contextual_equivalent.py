import json

from experiments.replay_longmemeval_contextual_equivalent import (
    _copy_failed_task_markdown_cache,
)


def test_failed_cache_replay_omits_only_the_verifier_that_must_be_retried(tmp_path):
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    rows = (
        {
            "cache_key": "selector",
            "prompt_version": "contextual-set-selector-v2",
            "messages": [{"content": "Question text"}],
            "content": "selector response",
        },
        {
            "cache_key": "verifier",
            "prompt_version": "contextual-set-verifier-v2",
            "messages": [{"content": "Question text"}],
            "content": "invalid verifier response",
        },
    )
    (source / "raw_trace.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )

    copied = _copy_failed_task_markdown_cache(
        source,
        target,
        ("Question text",),
        source_commit="a" * 40,
        retry_prompt_versions_by_question={
            "Question text": {"contextual-set-verifier-v2"}
        },
    )

    replayed = [
        json.loads(line)
        for line in (target / "raw_trace.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert copied == 1
    assert [row["cache_key"] for row in replayed] == ["selector"]
