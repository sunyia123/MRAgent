from experiments.build_locomo_transfer_manifest import _conversation_chains


def test_transfer_chain_requires_shared_evidence_and_matched_unrelated_control():
    record = {
        "sample_id": "conv-x",
        "qa": [
            {
                "question": "When did Alex visit the gallery?",
                "answer": "Monday",
                "evidence": ["D1:1"],
                "category": 2,
            },
            {
                "question": "Who joined Alex at the gallery?",
                "answer": "Sam",
                "evidence": ["D1:1", "D2:2"],
                "category": 2,
            },
            {
                "question": "When did Robin cook dinner?",
                "answer": "Tuesday",
                "evidence": ["D3:1"],
                "category": 2,
            },
        ],
    }

    chains = _conversation_chains(record)

    assert len(chains) == 1
    chain = chains[0]
    assert chain["source_question_id"] == "conv-x:q1"
    assert chain["related_question_id"] == "conv-x:q2"
    assert chain["unrelated_question_id"] == "conv-x:q3"
    assert chain["shared_evidence_turn_ids"] == ["D1:1"]
    assert set(chain["source_evidence_turn_ids"]).isdisjoint(
        chain["unrelated_evidence_turn_ids"]
    )
