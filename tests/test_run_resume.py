from run import expected_preprocess_records, jsonl_line_count


def test_jsonl_line_count_ignores_blank_lines(tmp_path):
    path = tmp_path / "cache.json"
    path.write_text('{"a": 1}\n\n{"b": 2}\n', encoding="utf-8")

    assert jsonl_line_count(str(path)) == 2
    assert jsonl_line_count(str(tmp_path / "missing.json")) == 0


def test_expected_preprocess_records_respects_lm_batch_only():
    sample = {f"session_{index}": "text" for index in range(1, 6)}

    assert expected_preprocess_records("LM", sample, lm_batch=2) == 3
    assert expected_preprocess_records("locomo", sample, lm_batch=2) == 5
