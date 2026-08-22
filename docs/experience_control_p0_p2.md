# Experience Control P0—P2

## Scope

This branch pins MRAgent at `7441506db984b7c4da32e8dbeb2527f2e351270a` and implements only P0—P2:

- bounded upstream execution on two official records per benchmark;
- backend-agnostic task, memory, candidate-pool, reader, and sidecar objects;
- one `MRAgentMemoryBackend` conversion boundary;
- frozen candidate-pool persistence;
- a fixed Reader that receives only the question and selected memory cards.

Selection, pair interaction, contribution review, reflection, intervention audit, and full experiments are intentionally not implemented in this stage.

## Security and model configuration

No API key is stored in the repository. Set keys only in the process environment.

```powershell
$env:OPENAI_COMPATIBLE_API_KEY = $env:SILICONFLOW_API_KEY
$env:OPENAI_COMPATIBLE_BASE_URL = 'https://api.siliconflow.cn/v1'
$env:EMBEDDING_API_KEY = $env:SILICONFLOW_API_KEY
$env:EMBEDDING_BASE_URL = 'https://api.siliconflow.cn/v1'
$env:EMBEDDING_MODEL = 'BAAI/bge-m3'
$env:MODEL_TEMPERATURE = '0.1'
$env:REWRITE_RETRY_TEMPERATURE = '0.1'
$env:KEYWORD_RETRY_TEMPERATURE = '0.1'
$env:LLM_TIMEOUT_SECONDS = '180'
$env:LLM_SDK_MAX_RETRIES = '1'
$env:LLM_CALL_MAX_ATTEMPTS = '1'
$env:LLM_STREAM_TEXT = 'true'
$env:LLM_MAX_TOKENS = '16384'
$env:LLM_DISABLE_THINKING = 'true'
```

The requested chat alias is `deepseekv4flash`, mapped to `deepseek-ai/DeepSeek-V4-Flash`.

## Reproduce

```powershell
uv python install 3.10
uv venv --python 3.10 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt pydantic pyyaml pandas pyarrow scipy pytest pytest-cov
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\prepare_p0_data.py
.\.venv\Scripts\python.exe scripts\run_p0_baseline.py
```

P0 uses `upstream_user_only` for the original LongMemEval baseline. The corrected main setting is available through `--lm-turn-policy full`; it preserves both user and assistant turns in the loader and graph store.

P2 acceptance reuses the P0 graph artifacts and performs only two new Markdown model calls per benchmark:

```powershell
.\.venv\Scripts\python.exe scripts\run_p2_acceptance.py --data LM --model deepseekv4flash --file p0_user --ca 1 --lm_batch 1 --lm-turn-policy upstream_user_only
.\.venv\Scripts\python.exe scripts\run_p2_acceptance.py --data locomo --model deepseekv4flash --file p0
```

Candidate pools are frozen under `runs/candidate_pools/<dataset>/<task_id>.json`. The acceptance runner reloads the frozen file before invoking the Reader; a second write with different content fails instead of silently replacing the pool.

## Leakage boundary

Dataset adapters produce `OnlineTask` objects containing only task ID, conversation ID, question, temporal anchor, and visible sessions. Gold answers, official evidence, question type/category, and Judge results are returned only by separate `eval_labels()` methods. The candidate and Reader APIs do not accept gold answers, official evidence, question type, or Judge output.

Model-facing experience-control prompts are natural-language Markdown. JSON and JSONL remain persistence and trace formats only. The untouched upstream baseline continues to use its original JSON protocol because changing that protocol would no longer be an upstream baseline.
