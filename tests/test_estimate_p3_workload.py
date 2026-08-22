import json

from experiments.estimate_p3_workload import estimate_workload


def test_estimate_workload_counts_unique_locomo_conversation_sessions(tmp_path):
    lm_path = tmp_path / "lm.json"
    locomo_path = tmp_path / "locomo.json"
    sessions = [{"turns": [{}, {}]}, {"turns": [{}]}]
    lm_path.write_text(
        json.dumps([{"sessions": sessions}, {"sessions": [sessions[0]]}]),
        encoding="utf-8",
    )
    locomo_path.write_text(
        json.dumps(
            [
                {"conversation_id": "c1", "sessions": sessions},
                {"conversation_id": "c1", "sessions": sessions},
            ]
        ),
        encoding="utf-8",
    )

    result = estimate_workload(lm_path, locomo_path)

    assert result["longmemeval"]["session_count"] == 3
    assert result["locomo"]["session_count"] == 2
    assert result["preprocessing_model_call_lower_bound"] == 10
