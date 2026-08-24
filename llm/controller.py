import sys, os
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
import json
import time
from pathlib import Path
from typing import List, Dict, Any, Optional, Callable, Tuple, Union
from openai import OpenAI, APIStatusError, APIConnectionError, APIResponseValidationError
from prompts.prompts import Prompts
from common.utils import extract_json_from_content
from common import config
import logging
logger = logging.getLogger(__name__)

class LLM:
    def __init__(
            self,
            *,
            api_key: str | None = None,
            usage_log_path: str | None = None,
            usage_role: str = "unscoped",
            usage_task_id: str = "unscoped",
    ):
        self.client = OpenAI(api_key=api_key or config.API_KEY,
                             base_url=config.OPENROUTER_URL,
                             timeout=config.LLM_TIMEOUT_SECONDS,
                             max_retries=config.LLM_SDK_MAX_RETRIES)
        self.model = config.MODEL
        self._last_call_attempts = 0
        self._last_markdown_usage = None
        self.usage_log_path = Path(usage_log_path) if usage_log_path else None
        self.usage_role = usage_role
        self.usage_task_id = usage_task_id

    def set_usage_context(self, *, role: str, task_id: str) -> None:
        self.usage_role = role
        self.usage_task_id = task_id

    def _record_provider_request(
            self,
            *,
            model: str,
            latency_seconds: float,
            response=None,
            error: Exception | None = None,
    ) -> None:
        usage_log_path = getattr(self, "usage_log_path", None)
        if usage_log_path is None:
            return
        usage = getattr(response, "usage", None)
        record = {
            "task_id": self.usage_task_id,
            "role": self.usage_role,
            "request_count": 1,
            "prompt_tokens": getattr(usage, "prompt_tokens", None),
            "completion_tokens": getattr(usage, "completion_tokens", None),
            "retries": 0,
            "latency_seconds": latency_seconds,
            "model": model,
            "status": "failed" if error else "succeeded",
            "error_type": type(error).__name__ if error else None,
            "status_code": getattr(error, "status_code", None) if error else None,
        }
        usage_log_path.parent.mkdir(parents=True, exist_ok=True)
        with usage_log_path.open("a", encoding="utf-8", newline="\n") as output:
            output.write(json.dumps(record, ensure_ascii=False) + "\n")
            output.flush()

    def _stream_text(self, messages, model, temperature) -> str:
        request = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "top_p": 1.0,
            "seed": 66,
            "stream": True,
        }
        if config.LLM_MAX_TOKENS is not None:
            request["max_tokens"] = config.LLM_MAX_TOKENS
        if config.LLM_DISABLE_THINKING:
            request["extra_body"] = {"enable_thinking": False}
        started_at = time.perf_counter()
        try:
            stream = self.client.chat.completions.create(**request)
            parts = []
            for chunk in stream:
                if not chunk.choices:
                    continue
                content = chunk.choices[0].delta.content
                if content:
                    parts.append(content)
        except Exception as error:
            self._record_provider_request(
                model=model,
                latency_seconds=time.perf_counter() - started_at,
                error=error,
            )
            raise
        self._record_provider_request(
            model=model,
            latency_seconds=time.perf_counter() - started_at,
        )
        return "".join(parts)

    def chat_with_tool(
            self,
            *,
            messages: List[Dict[str, Any]],
            model: str = config.MODEL,
            tools: Optional[List[Dict[str, Any]]] = None,
            tool_choice: Optional[Any] = "auto",
            use_tool: bool = True,
            temperature: float = config.MODEL_TEMPERATURE,
            top_p: float = 1.0,
            seed: Optional[int] = 66,
            max_retries: int = config.LLM_CALL_MAX_ATTEMPTS,
            backoff: float = 1.5,
            **extra  # extra params, e.g. response_format
    ):
        """
        Robust wrapper around client.chat.completions.create:
        - catches 429/5xx/connection/validation errors with exponential backoff
        - supports passing tools / tool_choice
        - returns the OpenAI SDK ChatCompletion object
        """
        req = dict(
            model=model,
            messages=messages,
            temperature=temperature,
            top_p=top_p,
            seed=seed,
        )
        if config.LLM_MAX_TOKENS is not None:
            req["max_tokens"] = config.LLM_MAX_TOKENS
        if config.LLM_DISABLE_THINKING:
            req["extra_body"] = {"enable_thinking": False}
        if use_tool:
            req["tools"] = tools
            req["tool_choice"] = tool_choice
        if extra:
            req.update(extra)

        last_exc: Optional[Exception] = None
        for attempt in range(1, max_retries + 1):
            self._last_call_attempts = attempt
            started_at = time.perf_counter()
            try:
                resp =  self.client.chat.completions.create(**req)
                self._record_provider_request(
                    model=model,
                    latency_seconds=time.perf_counter() - started_at,
                    response=resp,
                )
                return resp
            except APIStatusError as e:
                self._record_provider_request(
                    model=model,
                    latency_seconds=time.perf_counter() - started_at,
                    error=e,
                )
                status = getattr(e, "status_code", None)
                text = getattr(getattr(e, "response", None), "text", "") or ""
                logger.warning(f"APIStatusError {status}: {text[:400]}")
                if status in (429, 500, 502, 503, 504) and attempt < max_retries:
                    time.sleep(backoff ** attempt)
                    continue
                elif status == 400:
                    return "400"
                last_exc = e
                break


            except (APIConnectionError, APIResponseValidationError) as e:
                self._record_provider_request(
                    model=model,
                    latency_seconds=time.perf_counter() - started_at,
                    error=e,
                )
                logger.warning(f"Connection/Validation error: {repr(e)}")
                if attempt < max_retries:
                    time.sleep(backoff ** attempt)
                    continue
                last_exc = e
                break

            except Exception as e:
                self._record_provider_request(
                    model=model,
                    latency_seconds=time.perf_counter() - started_at,
                    error=e,
                )
                logger.warning(f"Unexpected error: {repr(e)}", exc_info=True)
                if attempt < max_retries:
                    time.sleep(backoff ** attempt)
                    continue
                last_exc = e
                break

        if last_exc:
            raise last_exc

    def chat_with_tools_once(
            self,
            *,
            system_prompt: Optional[str],
            user_obj: Dict[str, Any],
            tools: Optional[List[Dict[str, Any]]] = None,
            tool_choice: Optional[Any] = "auto",
            model: str = config.MODEL,
            temperature: float = config.MODEL_TEMPERATURE,
            # an executor: takes one or a list of tool_calls, returns one or many tool messages (dict or list[dict])
            category: Union[str, int],
            execute_tool: Optional[Callable] = None,
            max_rounds: int = config.MAX_ROUNDS,  # max rounds (assistant->tool->assistant is one round)
            max_tool_calls: int = config.MAX_TOOL_CALLS,  # max tool calls per session (safety cap)
            **extra
    ) -> Tuple[str, list]:
        """
        Return the full messages array:
        [system, user, assistant(may have tool_calls), tool(...), assistant, tool(...), assistant(final)]
        The final answer is in messages[-1]["content"].
        """

        def _append_if_list(target_list: List[Dict[str, Any]], maybe_list_or_item):
            if maybe_list_or_item is None:
                return
            if isinstance(maybe_list_or_item, list):
                target_list.extend(maybe_list_or_item)
            else:
                target_list.append(maybe_list_or_item)

        # -------- init conversation --------
        messages: List[Dict[str, Any]] = []
        if system_prompt:
            if category == 3:
                messages.append({"role": "system", "content": Prompts.ANSWER_SYSTEM_TOOL_PROMPT3})
            else:
                # [fix] previously hard-coded ANSWER_SYSTEM_TOOL_PROMPT, ignoring the passed system_prompt,
                # so LM's ANSWER_SYSTEM_TOOL_PROMPT_LM (temporal/how-many rules) never took effect. Use the passed value.
                messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": json.dumps(user_obj, ensure_ascii=False)})


        tool_calls_used = 0

        # -------- multi-round loop: assistant -> (tools) -> assistant --------
        for round_id in range(1, max_rounds + 1):
            # 1) get the model reply (collect the full message before executing any tool_call)

            if round_id == max_rounds:
                messages[0]["content"] = Prompts.ANSWER_SYSTEM_PROMPT_FINAL
                messages.append({'role': 'user',
                                 'content': 'This is the final round. You must select the answer mode and output the final answer only. '})
            if (round_id == max_rounds-1) and (category == 2):
                messages.append({'role': 'user',
                                 'content': 'This is the final tool round. You must call query_conversation_time for relevant event. '})
            logger.info(f"---------- input (round {round_id}) ---------")
            comp = self.chat_with_tool(
                messages=messages,
                model=model,
                tools=tools,
                tool_choice=tool_choice,
                stream=False,  # important: receive the full message first
                # keep if the SDK supports parallel tool calls; ignore otherwise
                parallel_tool_calls=True,
                temperature=temperature,
                **extra
            )
            if comp == "400":
                return "no information available", []
            if comp is None or not getattr(comp, "choices", None):
                logger.warning(f"LLM returned empty/None choices at round {round_id}, treating as no answer.")
                return "no information available", []
            msg = comp.choices[0].message.model_dump()
            messages.append(msg)

            logger.info(f"---------- output (round {round_id}) ---------")
            logger.info(msg)

            # 2) if the assistant text already gives a JSON answer, try to parse it
            raw_content = msg.get("content") or ""
            try:
                ans_obj = extract_json_from_content(raw_content)
            except Exception as e:
                logger.debug(f"extract_json failed (round {round_id}): {e}; head={raw_content[:200]!r}")
                ans_obj = {"answer": "no information available", "supports": []}

            if isinstance(ans_obj, dict) and ans_obj.get("mode") == "answer":
                # final answer obtained
                logger.info(f"[round {round_id}] final answer: {ans_obj}")
                break

            # 3) if tools are needed and an executor is provided: run all tool_calls
            tool_calls = msg.get("tool_calls") or []
            if tool_calls and execute_tool:
                # accounting and safety cap
                if tool_calls_used + len(tool_calls) > max_tool_calls:
                    # exceeded the safety cap; truncate
                    tool_calls = tool_calls[: max(0, max_tool_calls - tool_calls_used)]
                tool_calls_used += len(tool_calls)

                tool_results_messages: List[Dict[str, Any]] = []

                # execute all tool_calls in one batch; normalize to list[dict]
                batch_result = execute_tool(tool_calls)
                if isinstance(batch_result, list):
                    tool_results = batch_result
                elif isinstance(batch_result, dict):
                    tool_results = [batch_result]
                else:
                    tool_results = []

                # write results (must be role="tool" messages) back into messages
                # if the executor returned only content, wrap it as a standard tool message
                # allow the executor to return full tool messages; otherwise fill them in
                for idx, tc in enumerate(tool_calls):
                    # match the current tool_call's result; tolerate non-1:1 returns from execute_tool
                    r = tool_results[idx] if idx < len(tool_results) else None
                    if r and r.get("role") == "tool" and r.get("tool_call_id"):
                        # already a full tool message
                        tool_results_messages.append(r)
                    else:
                        # wrap
                        content = r if isinstance(r, str) else json.dumps(r or {}, ensure_ascii=False)
                        tool_results_messages.append({
                            "role": "tool",
                            "tool_call_id": tc.get("id"),
                            "name": (tc.get("function") or {}).get("name", "memory_dispatcher"),
                            "content": content
                        })

                # feed back all tool results, then continue to the next round
                _append_if_list(messages, tool_results_messages)

                # next round: let the model decide after seeing the tool results
                tool_choice = "auto"  # keep auto for later rounds
                continue

            # 4) no tool_calls: either it answered (broke above), or it won't call tools anymore
            #    so end the loop and return the current messages.
            logger.info(f"[round {round_id}] no tool_calls; finish.")
            continue

        return ans_obj.get("answer"), ans_obj.get("supports")

    def chat_text(
            self,
            *,
            messages: List[Dict[str, Any]],
            tools: Optional[List[Dict[str, Any]]] = None,
            tool_choice: Optional[Any] = "auto",
            model: str = config.MODEL,
            temperature: float = config.MODEL_TEMPERATURE,
            **extra
    ) -> str:

        max_attempts = config.LLM_CALL_MAX_ATTEMPTS
        json_out = None

        for attempt in range(max_attempts):
            if config.LLM_STREAM_TEXT:
                text = self._stream_text(messages, model, temperature)
            else:
                comp = self.chat_with_tool(
                    messages=messages, model=model, tools=tools, tool_choice=tool_choice, use_tool=False,
                    temperature=temperature, **extra
                )
                ch0 = comp.choices[0]
                msg = getattr(ch0, "message", None)

                if msg is not None:
                    c = msg.content
                    if isinstance(c, list):  # rich content structure
                        text = "".join(
                            getattr(p, "text", "") for p in c
                            if getattr(p, "type", "") == "text"
                        )
                    else:
                        text = c or ""
                else:
                    text = getattr(ch0, "text", "") or ""

            try:
                json_out = json.loads(text)
                break
            except json.JSONDecodeError:
                try:
                    json_out = extract_json_from_content(text)
                    break
                except (json.JSONDecodeError, ValueError) as e:
                    # log the error and keep retrying even if parsing fails
                    logger.warning(f"chat_text: failed to parse JSON on attempt {attempt}: {e}")
                    continue
        return json_out

    def chat_markdown(
            self,
            messages: List[Dict[str, str]],
            *,
            temperature: float = config.MODEL_TEMPERATURE,
            model: str = config.MODEL,
    ) -> str:
        """Return unparsed natural-language Markdown for experience-control calls."""
        self._last_markdown_usage = None
        if config.LLM_STREAM_TEXT:
            return self._stream_text(messages, model, temperature)
        try:
            comp = self.chat_with_tool(
                messages=messages,
                model=model,
                use_tool=False,
                temperature=temperature,
            )
        except Exception:
            self._last_markdown_usage = {
                "prompt_tokens": None,
                "completion_tokens": None,
                "retries": max(0, self._last_call_attempts - 1),
            }
            raise
        if comp is None or not getattr(comp, "choices", None):
            raise RuntimeError("model returned no Markdown response")
        usage = getattr(comp, "usage", None)
        self._last_markdown_usage = {
            "prompt_tokens": getattr(usage, "prompt_tokens", None),
            "completion_tokens": getattr(usage, "completion_tokens", None),
            "retries": max(0, self._last_call_attempts - 1),
        }
        content = comp.choices[0].message.content
        if isinstance(content, list):
            return "".join(
                getattr(part, "text", "")
                for part in content
                if getattr(part, "type", "") == "text"
            )
        return content or ""

    def consume_markdown_usage(self):
        """Return and clear usage for the immediately preceding Markdown call."""
        usage = self._last_markdown_usage
        self._last_markdown_usage = None
        return usage






