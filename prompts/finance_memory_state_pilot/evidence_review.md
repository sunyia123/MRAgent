# Finance memory-state pilot evidence review protocol

Version: finance-pilot-evidence-review-v1

## Role

You are an independent evidence reviewer. You do not rerun the method, change raw outputs, or infer hidden model reasoning. Review only the files named below.

## Inputs

1. The frozen manifest for the 12 pilot tasks.
2. The final results.jsonl bound to commit 30c4917bce6c7af5d6ebca604e88acedcda3cb10.
3. Per-task rendered prompts, raw responses and parsed outputs.
4. The protocol, JSON Schema and source snapshot.

## Per-task checks

For each task:

1. Verify that every selected memory belongs to the frozen candidate pool and predates the task decision time.
2. Verify that the state assessment cites fields or historical outcomes visible before the current result.
3. Check whether the labels effective, condition_mismatch and insufficient_evidence are supported by the cited task state and memory condition. Do not treat the label as ground truth.
4. Check whether the update action refers to the selected memory and current matured outcome, and whether the rationale distinguishes one result from repeated evidence.
5. Check whether the intervention comparison is read correctly:
   - beneficial means the intervention changes an incorrect answer to correct;
   - harmful means the intervention changes a correct answer to incorrect;
   - no_effect means correctness is unchanged;
   - indeterminate means the planned intervention was not executed.
6. Record one of:
   - supported: the stored interpretation follows from the visible files;
   - query: the interpretation is plausible but needs manual confirmation;
   - contradicted: the stored interpretation conflicts with visible evidence.

## Aggregate checks

Recalculate:

- five-condition correct counts and accuracy;
- state-conditioned versus unfiltered-top4 paired changes;
- average selected memory count and tokens;
- state-label, update-action and intervention distributions;
- any concentration by stock or market trend.

## Output requirements

Write a Markdown report containing:

- reviewer identifier and protocol version;
- exact input paths and result SHA-256;
- a 12-row table with task ID, state-label review, update review, intervention review, overall status and short evidence;
- recalculated aggregate values;
- disagreements or queries;
- allowed and disallowed claim wording.

Do not write that the pilot proves general financial performance, forgetting effectiveness, abstraction effectiveness, long-term evolution, causality, or reinforcement-learning effectiveness.
