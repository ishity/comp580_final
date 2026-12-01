#!/usr/bin/env python
"""Run (instance x model x trial) through the same path RUSH Lab uses, and log every run.

Run it with the harness's own interpreter, from anywhere:

    harness/nanoagent/.venv/bin/python scripts/run_matrix.py --models deepseek/deepseek-v4-flash-0731 \
        --trials 3 --tag task0

What it does, and why each part matches the app:

* It starts the harness's own web app (`nanoagent.web.app.create_app`) in this process, on
  127.0.0.1, from `deploy/railway/nanoagent.yaml` with the overrides RUSH Lab's
  helpinghands/src/runner/lab.mjs passes (`run_models=true`, `include_reasoning=true`, its own
  workspaces/installs/uv_cache folders, the venv's python as plugin_python). The working
  directory is harness/nanoagent, the folder lab.mjs runs NanoAgent in.
* It installs each plugin as RUSH does: `nanoagent.plugin.package.pack` and
  `PUT /v1/installs/<sha256>`.
* Each run is `POST /v1/workspaces/<run id>/installs/<sha256>/runs` with the body RUSH's
  server sends for an app prompt (helpinghands/src/server/routes/ai.js composeRequest and
  ai-settings.js forRun): `{input, messages: [], model: {provider: openrouter, model}}`. No
  `settings` and no `instructions`, as for a member whose Settings -> AI are empty. A new
  session per run, so `messages` is empty.
* Each run gets a new, empty workspace folder, so no ledger from an earlier run can leak in;
  the script checks there is no `ledgers/` before it starts and saves the run's `ledgers/` after.

The only thing added is a passive recorder: wrappers around four harness functions that call
the original unchanged and write down what they saw (each model reply's finish_reason, usage,
provider and text; each agent run's stop reason and whether it reached the last-step prompt;
each task attempt's arguments, verdict or exception). It changes no argument, return value or
exception. The API key is read from ~/.config/openrouter.env into this process's environment
and is never written anywhere.

Outputs, under --out (default logs/raw), one line per record, never rewritten:
  <tag>.runs.jsonl      one per outer run (a user message to the plugin's agent)
  <tag>.attempts.jsonl  one per inner task attempt (one TaskTool call = one task agent run)
  <tag>.calls.jsonl     one per model request, outer and inner, with the reply's text
  events/<run_id>.jsonl the run's SSE events (deltas and graph patches left out)
  workspaces/<run_id>/  the run's ledgers/ folder and its file list
"""

from __future__ import annotations

import argparse
import asyncio
import contextvars
import datetime as dt
import hashlib
import json
import os
import random
import secrets
import shutil
import socket
import subprocess
import sys
import time
import traceback
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
NANO = ROOT / "harness" / "nanoagent"
KEY_FILE = Path.home() / ".config" / "openrouter.env"
DEFAULT_STATE = ROOT / ".state"  # installs, uv cache, scratch workspaces (git-ignored)
HARNESS_VARIANT_BASELINE = "baseline"
# Each harness variant is the same web app with these config overrides (nanoagent.web.config).
VARIANTS = {
    "baseline": [],
    "cap_aware": ["cap_aware=true"],
    "recover_only": ["recover_truncation=true"],
    "submit_only": ["submit_at_last_step=true"],
}
# Provider pin (--pin model=Provider, --backup model=Provider): every request of that model, in
# every variant, goes to that provider with fallbacks off. Current pin per model; see PIN_RULE.
PIN: dict[str, str] = {}
BACKUP: dict[str, str] = {}
PIN_RULE = """Infrastructure failure (rule of 2026-11-29, set before the main experiment started): an
attempt (inner or outer agent run) that ends because a model request failed on the provider side,
whatever the model wrote, makes its run an infrastructure failure. Provider side means, after the
backend's own retries: HTTP 404/408/409/429 or any 5xx, an upstream rate limit or "Provider returned
error", "No endpoints found", or a connection/timeout/stream error without a status. Not provider
side: 400/401/403/413/422 (the request itself; e.g. the context-length rejection). The same for both
variants. Such a run stays in the logs with infra_affected true and counted_in_results false; it is
left out of success and token totals, and its cell is queued again at the end. A cell that is an
infrastructure failure 3 times in a row is not tried again; the skip is logged in <tag>.pins.jsonl
and the cell is reported as skipped. When a model's runs have been infrastructure failures without a
break for 60 minutes, its pin switches to its backup provider for both variants for the rest of the
matrix (logged in <tag>.pins.jsonl); a model with no backup stops the matrix instead, to be reported
and resumed with --resume."""
INFRA_CODES = {404, 408, 409, 429} | set(range(500, 600))
NOT_INFRA_CODES = {400, 401, 403, 413, 422}
INFRA_MARKERS = ("rate-limited", "rate limit", "Provider returned error", "No endpoints found", "upstream",
                 "APIConnectionError", "APITimeoutError", "ReadTimeout", "ConnectTimeout", "RemoteProtocolError",
                 "InternalServerError", "ServiceUnavailable", "overloaded",
                 # Added after the ablation (2026-11-30): the stream from the provider dropped mid-reply
                 # ("APIError: Network connection lost."). Unrelated to the model's output, so covered
                 # by the rule as written; the marker list had missed it (NOTES.md).
                 "Network connection lost")
MAX_INFRA_PER_CELL = 3
OUTAGE_SECONDS = 3600

# ----------------------------------------------------------------------------------------------
# Passive recorder
# ----------------------------------------------------------------------------------------------

ATTEMPT: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar("attempt", default=None)
CALL: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar("call", default=None)
# One run at a time (runs are sequential), so the run being recorded is a plain global.
RUN: dict[str, Any] | None = None


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def _chars(value: Any) -> int:
    if value is None:
        return 0
    return len(value) if isinstance(value, str) else len(json.dumps(value, default=str))


def _breakdown(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> dict[str, int]:
    """Characters of the request by part: where prompt tokens come from."""
    out = {"system": 0, "user": 0, "assistant_content": 0, "assistant_reasoning": 0, "assistant_tool_calls": 0,
           "tool_results": 0, "tool_schemas": _chars(tools or [])}
    for message in messages:
        role = message.get("role")
        if role == "system":
            out["system"] += _chars(message.get("content"))
        elif role == "user":
            out["user"] += _chars(message.get("content"))
        elif role == "assistant":
            out["assistant_content"] += _chars(message.get("content"))
            out["assistant_reasoning"] += _chars(message.get("reasoning_content") or message.get("reasoning"))
            out["assistant_tool_calls"] += _chars(message.get("tool_calls"))
        elif role == "tool":
            out["tool_results"] += _chars(message.get("content"))
    return out


def install_recorder() -> None:
    from nanoagent.core.agent import _LAST_STEP_PROMPT, Agent
    from nanoagent.core import agent as agent_module

    truncation_prompt = getattr(agent_module, "_TRUNCATION_PROMPT", None)
    final_prompt = getattr(agent_module, "_FINAL_TOOL_PROMPT", "").format(tool="submit") or None
    last_step_prompts = {_LAST_STEP_PROMPT, final_prompt} - {None}
    from nanoagent.inference import backends as _backends  # noqa: F401  (import side effects only)
    from nanoagent.inference.backend import retry_async
    from nanoagent.inference.backends import sglang
    from nanoagent.web.plugin_agent import TaskTool

    ChatBackend = sglang.ChatBackend
    orig_generate = ChatBackend.generate
    orig_consume = ChatBackend._consume_stream
    orig_to_response = ChatBackend._to_response
    orig_agent_run = Agent.run
    orig_task_run = TaskTool.run

    def _cost_of(obj: Any, rec: dict[str, Any]) -> None:
        """OpenRouter's own charge for the request, from the reply's usage (``usage.cost``), which the
        harness's usage normalisation does not keep. Read here, beside it, unchanged."""
        usage = getattr(obj, "usage", None)
        if usage is None:
            return
        extra = getattr(usage, "model_extra", None) or {}
        cost = getattr(usage, "cost", None)
        if cost is None:
            cost = extra.get("cost")
        if cost is not None:
            rec["cost_openrouter"] = float(cost)
            rec["cost_source"] = "response"
            rec["cost_details"] = extra.get("cost_details")
            rec["is_byok"] = extra.get("is_byok")

    def _provider_of(obj: Any, rec: dict[str, Any]) -> None:
        extra = getattr(obj, "model_extra", None) or {}
        for key in ("provider", "id", "model"):
            if rec.get(key) is None:
                value = getattr(obj, key, None) or extra.get(key)
                if value is not None:
                    rec[key] = value

    async def generate(self, messages, *, tools=None, on_delta=None):  # type: ignore[no-untyped-def]
        run = RUN
        attempt = ATTEMPT.get()
        rec: dict[str, Any] = {
            "run_id": run["run_id"] if run else None,
            "scope": "inner" if attempt is not None else "outer",
            "attempt_index": attempt["attempt_index"] if attempt is not None else None,
            "request_index": len(run["calls"]) if run else None,
            "model_requested": self._base_kwargs.get("model"),
            "started_utc": _now(),
            "stream": on_delta is not None,
            "n_messages": len(messages),
            "request_chars": _breakdown(messages, tools),
            "last_step_prompt_in_request": any(
                m.get("role") == "user" and m.get("content") in last_step_prompts for m in messages
            ),
            # The cap-aware last step: the submit-only prompt was appended and only submit offered.
            "final_submit_step": bool(final_prompt) and bool(messages) and messages[-1].get("content") == final_prompt,
            "truncation_prompts_in_request": sum(
                1 for m in messages if m.get("role") == "user" and truncation_prompt and m.get("content") == truncation_prompt
            ),
            "tools_offered": [(t.get("function") or {}).get("name") for t in tools or []],
            "provider_pinned": PIN.get(self._base_kwargs.get("model")),
            "provider": None, "id": None, "model": None,
            "http_errors": [],
        }
        token = CALL.set(rec)
        t0 = time.monotonic()
        try:
            response = await orig_generate(self, messages, tools=tools, on_delta=on_delta)
        except BaseException as error:
            rec["latency_s"] = time.monotonic() - t0
            rec["error"] = f"{type(error).__name__}: {error}"[:2000]
            if run is not None:
                run["calls"].append(rec)
            raise
        finally:
            CALL.reset(token)
        rec["latency_s"] = time.monotonic() - t0
        rec.update(
            finish_reason=response.finish_reason,
            usage=dict(response.usage or {}),
            cost=response.cost,
            response_error=response.error,
            n_tool_calls=len(response.tool_calls),
            tool_calls=[{"name": c.name, "arguments": c.arguments} for c in response.tool_calls],
            content=response.text,
            reasoning=response.reasoning,
            content_chars=_chars(response.text),
            reasoning_chars=_chars(response.reasoning),
            # Some OpenRouter providers report "tool_calls" for a reply that hit the output cap
            # mid tool call (its arguments are then broken JSON), so the cap is checked too.
            max_tokens=self._base_kwargs.get(self.token_budget_param),
            cut_off=response.finish_reason == "length" or _at_cap(response.usage, self._base_kwargs.get(self.token_budget_param)),
            cut_off_in_tool_call=bool(response.tool_calls) and _at_cap(response.usage, self._base_kwargs.get(self.token_budget_param)),
        )
        if run is not None:
            run["calls"].append(rec)
        return response

    class _Tee:
        def __init__(self, stream: Any, rec: dict[str, Any] | None) -> None:
            self._stream, self._rec = stream, rec

        def __aiter__(self):  # type: ignore[no-untyped-def]
            return self._gen()

        async def _gen(self):  # type: ignore[no-untyped-def]
            async for chunk in self._stream:
                if self._rec is not None:
                    _provider_of(chunk, self._rec)
                    _cost_of(chunk, self._rec)
                yield chunk

        async def close(self) -> None:
            await self._stream.close()

    async def consume(self, stream, on_delta):  # type: ignore[no-untyped-def]
        return await orig_consume(self, _Tee(stream, CALL.get()), on_delta)

    def to_response(self, response):  # type: ignore[no-untyped-def]
        rec = CALL.get()
        if rec is not None:
            _provider_of(response, rec)
            _cost_of(response, rec)
        return orig_to_response(self, response)

    async def create_with_retry(self, kwargs):  # type: ignore[no-untyped-def]
        rec = CALL.get()
        pinned = PIN.get(kwargs.get("model"))
        if pinned is not None:
            # The only change this script makes to a request: route it to one provider, the same
            # way for every variant (see PIN_RULE). Everything else is passed through unchanged.
            extra = dict(kwargs.get("extra_body") or {})
            extra["provider"] = {**(extra.get("provider") or {}), "order": [pinned], "allow_fallbacks": False}
            kwargs = {**kwargs, "extra_body": extra}

        async def once():  # type: ignore[no-untyped-def]
            try:
                return await self._client.chat.completions.create(**kwargs)
            except Exception as error:
                if rec is not None:
                    rec["http_errors"].append({"utc": _now(), "error": f"{type(error).__name__}: {error}"[:500]})
                raise

        return await retry_async(
            lambda: once(),
            max_retries=self.max_retries,
            base_delay=self.retry_base_delay,
            max_delay=self.retry_max_delay,
            jitter=sglang._RETRY_JITTER,
            abort_errors=sglang._ABORT_ERRORS,
        )

    async def agent_run(self, task=None, **kwargs):  # type: ignore[no-untyped-def]
        attempt = ATTEMPT.get()
        rec: dict[str, Any] = {
            "scope": "inner" if attempt is not None else "outer",
            "max_steps": self._max_steps, "cost_limit": self._cost_limit,
            "token_limit": self._token_limit, "context_window": self._context_window,
            "tools": sorted(self._tools),
            "system_prompt": self._system_prompt,
            "started_utc": _now(),
        }
        result = None
        try:
            result = await orig_agent_run(self, task, **kwargs)
            return result
        except BaseException as error:
            rec["exception"] = f"{type(error).__name__}: {error}"[:2000]
            raise
        finally:
            rec["ended_utc"] = _now()
            if result is not None:
                rec.update(
                    stop_reason=str(result.stop_reason),
                    steps=result.steps,
                    usage=dict(result.usage),
                    cost=result.cost,
                    reached_last_step_prompt=any(
                        m.get("role") == "user" and m.get("content") in last_step_prompts for m in result.messages
                    ),
                    recoveries=sum(
                        1 for m in result.messages
                        if m.get("role") == "user" and truncation_prompt and m.get("content") == truncation_prompt
                    ),
                    tool_calls=[{"name": c["name"], "is_error": c["is_error"], "arguments": c["arguments"],
                                 "output": str(c["output"])[:4000]} for c in result.tool_calls],
                    answer=result.answer,
                    messages=result.messages,
                )
            if attempt is not None:
                attempt["agent"] = rec
            elif RUN is not None:
                RUN["outer_agents"].append(rec)

    async def task_run(self, **arguments):  # type: ignore[no-untyped-def]
        run = RUN
        rec: dict[str, Any] = {
            "run_id": run["run_id"] if run else None,
            "attempt_index": len(run["attempts"]) if run else None,
            "task": self.NAME,
            "arguments": arguments,
            "started_utc": _now(),
            "agent": None,
        }
        if run is not None:
            run["attempts"].append(rec)
        token = ATTEMPT.set(rec)
        t0 = time.monotonic()
        try:
            text = await orig_task_run(self, **arguments)
        except BaseException as error:
            rec["exception_type"] = type(error).__name__
            rec["exception"] = str(error)[:2000]
            raise
        finally:
            rec["latency_s"] = time.monotonic() - t0
            rec["ended_utc"] = _now()
            ATTEMPT.reset(token)
            # The workspace as this attempt left it (candidates, ledgers), read later to score what
            # could have been submitted. Copied after the attempt ends, so the agent never sees it.
            if run is not None and run.get("workspace") is not None:
                shutil.copytree(run["workspace"], run["snapshots"] / f"attempt{rec['attempt_index']}", dirs_exist_ok=True)
        try:
            body = json.loads(str(text))
            rec["verdict"] = body.get("verdict")
            rec["output_chars"] = _chars(body.get("output"))
        except ValueError:
            rec["verdict"] = None
        return text

    ChatBackend.generate = generate
    ChatBackend._consume_stream = consume
    ChatBackend._to_response = to_response
    ChatBackend._create_with_retry = create_with_retry
    Agent.run = agent_run
    TaskTool.run = task_run


# ----------------------------------------------------------------------------------------------
# Summaries
# ----------------------------------------------------------------------------------------------

def _usage_sum(calls: list[dict[str, Any]]) -> dict[str, int]:
    total = {"input_tokens": 0, "cached_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0, "total_tokens": 0}
    for call in calls:
        usage = call.get("usage") or {}
        total["input_tokens"] += usage.get("prompt_tokens", 0)
        total["cached_tokens"] += usage.get("cached_tokens", 0)
        total["output_tokens"] += usage.get("completion_tokens", 0)
        total["reasoning_tokens"] += usage.get("reasoning_tokens", 0)
        total["total_tokens"] += usage.get("total_tokens", usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0))
    return total


def _at_cap(usage: dict[str, Any] | None, cap: int | None) -> bool:
    return bool(cap) and (usage or {}).get("completion_tokens", 0) >= cap


def _cutoff(calls: list[dict[str, Any]]) -> dict[str, int]:
    cut = [c for c in calls if c.get("cut_off")]
    return {
        "cutoff_replies": len(cut),
        "cutoff_replies_in_tool_call": sum(bool(c.get("cut_off_in_tool_call")) for c in cut),
        "cutoff_reply_output_tokens": sum((c.get("usage") or {}).get("completion_tokens", 0) for c in cut),
        "cutoff_reply_total_tokens": sum((c.get("usage") or {}).get("total_tokens", 0) for c in cut),
    }


def _json_ok(text: Any) -> bool:
    try:
        json.loads(text or "")
        return True
    except (TypeError, ValueError):
        return False


def attempt_record(run: dict[str, Any], attempt: dict[str, Any], instance: dict[str, Any]) -> dict[str, Any]:
    calls = [c for c in run["calls"] if c["scope"] == "inner" and c["attempt_index"] == attempt["attempt_index"]]
    agent = attempt.get("agent") or {}
    verdict = attempt.get("verdict") or {}
    tool_calls = agent.get("tool_calls") or []
    submitted = any(c["name"] == "submit" and not c["is_error"] for c in tool_calls)
    stop = agent.get("stop_reason")
    limit_hit = stop if stop in ("max_steps_reached", "cost_limit", "token_limit", "context_window") else None
    exc = attempt.get("exception_type")
    if verdict:
        outcome = "valid" if verdict.get("valid") else "invalid"
    elif exc == "TaskNotSubmitted":
        outcome = "not_submitted"
    elif exc:
        outcome = f"error:{exc}"
    else:
        outcome = "unknown"
    cut = _cutoff(calls)
    usage = _usage_sum(calls)
    # Where the attempt ended badly, by the first cause that explains it.
    last = calls[-1] if calls else {}
    final_calls = [c for c in calls if c.get("final_submit_step")]
    if outcome == "not_submitted" and final_calls and final_calls[-1].get("cut_off"):
        # (d): cut off inside (or before) the submit call of the submit-only last step.
        failure = "cut_off_in_final_submit"
    elif outcome == "not_submitted" and last.get("cut_off") and not last.get("n_tool_calls"):
        failure = "cut_off_without_tool_call"
    elif outcome == "not_submitted" and limit_hit:
        failure = f"limit:{limit_hit}"
    elif outcome == "not_submitted":
        failure = "stopped_without_submit"
    elif outcome.startswith("error"):
        failure = outcome
    elif outcome == "invalid":
        failure = "verifier_invalid"
    else:
        failure = None
    return {
        "run_id": run["run_id"], "tag": run["tag"], "instance": instance["id"], "plugin": instance["plugin"],
        "task": instance["task"], "model": run["model"], "harness_variant": run["harness_variant"],
        "trial": run["trial"], "attempt_index": attempt["attempt_index"],
        "started_utc": attempt["started_utc"], "ended_utc": attempt.get("ended_utc"),
        "latency_s": attempt.get("latency_s"),
        "arguments": attempt["arguments"],
        "arguments_match_expected": attempt["arguments"] == instance["expected_input"],
        "steps": agent.get("steps"), "max_steps": agent.get("max_steps"),
        "stop_reason": stop, "limit_hit": limit_hit,
        "reached_last_step_prompt": agent.get("reached_last_step_prompt"),
        "submitted": submitted,
        # Cap-aware: truncation recoveries, and whether the submission came on the submit-only last step.
        "recoveries": agent.get("recoveries", 0),
        "reached_final_submit_step": bool(final_calls),
        "submitted_at_final_step": bool(final_calls) and any(
            t["name"] == "submit" and not t.get("is_error") for t in final_calls[-1].get("tool_calls", [])
            if _json_ok(t.get("arguments"))
        ),
        "outcome": outcome, "failure_reason": failure,
        "exception": attempt.get("exception"),
        "valid": verdict.get("valid"), "score": verdict.get("score"), "verifier_message": verdict.get("message"),
        "model_requests": len(calls), **usage, **cut,
        "tokens_if_cut_attempt": usage["total_tokens"] if cut["cutoff_replies"] else 0,
        "finish_reasons": [c.get("finish_reason") for c in calls],
        "tool_sequence": [c["name"] for c in tool_calls],
        "tool_errors": sum(1 for c in tool_calls if c["is_error"]),
        "http_errors": sum(len(c.get("http_errors", [])) for c in calls),
        "providers": sorted({c["provider"] for c in calls if c.get("provider")}),
    }


def _codes(text: str) -> set[int]:
    import re

    return {int(m) for m in re.findall(r"Error code: (\d{3})", text or "")}


def is_infra_text(text: str | None) -> bool:
    """Whether a failed request's error is on the provider side (PIN_RULE)."""
    if not text:
        return False
    codes = _codes(text)
    if codes & NOT_INFRA_CODES and not codes & INFRA_CODES:
        return False
    return bool(codes & INFRA_CODES) or any(marker in text for marker in INFRA_MARKERS)


def call_infra(call: dict[str, Any]) -> bool:
    """A request that failed for good (raised after the backend's retries, or came back carrying an
    upstream error) on the provider side. Such a failure ends the agent run it belongs to."""
    return is_infra_text(call.get("error")) or is_infra_text(call.get("response_error"))


def infra_errors(calls: list[dict[str, Any]]) -> list[str]:
    """The errors of the run's requests that failed for good on the provider side."""
    return [(c.get("error") or c.get("response_error"))[:300] for c in calls if call_infra(c)]


def infra_runs_from_calls(calls_path: Path) -> set[str]:
    """Run ids with at least one recorded call that failed on the provider side (call_infra)."""
    if not calls_path.exists():
        return set()
    return {c["run_id"] for c in map(json.loads, open(calls_path)) if call_infra(c)}


def run_record(run: dict[str, Any], instance: dict[str, Any], attempts: list[dict[str, Any]]) -> dict[str, Any]:
    calls = run["calls"]
    outer_calls = [c for c in calls if c["scope"] == "outer"]
    usage = _usage_sum(calls)
    cut = _cutoff(calls)
    outer = run["outer_agents"][0] if run["outer_agents"] else {}
    last = attempts[-1] if attempts else None
    any_valid = any(a["valid"] for a in attempts)
    # Whether the outer agent called the task again after each attempt (count of later attempts).
    for k, a in enumerate(attempts):
        a["later_attempts_in_run"] = len(attempts) - k - 1
    valid = bool(last and last["valid"])
    if run.get("terminal_type") == "error":
        stage, reason = "run", f"{run.get('terminal_code')}: {run.get('terminal_error')}"
    elif not attempts:
        stage, reason = "outer", "outer agent never called the task"
    elif not valid:
        stage, reason = "inner", last["failure_reason"]
    else:
        stage, reason = None, None
    return {
        "run_id": run["run_id"], "tag": run["tag"], "timestamp_utc": run["started_utc"],
        "task": instance["task"], "instance": instance["id"], "plugin": instance["plugin"], "role": instance["role"],
        "dataset": instance["expected_input"].get("dataset"),
        "model": run["model"], "harness_variant": run["harness_variant"], "trial": run["trial"],
        "harness_commit": run["harness_commit"], "harness_dirty": run["harness_dirty"],
        "repo_commit": run["repo_commit"], "repo_dirty": run["repo_dirty"],
        "plugin_commit": run["plugin_commit"], "plugin_dirty": run["plugin_dirty"], "plugin_sha256": run["plugin_sha256"],
        **usage,
        "turns": outer.get("steps"), "outer_stop_reason": outer.get("stop_reason"),
        "outer_reached_last_step_prompt": outer.get("reached_last_step_prompt"),
        "outer_requests": len(outer_calls), "inner_requests": len(calls) - len(outer_calls),
        "attempts": len(attempts),
        "attempt_outcomes": [a["outcome"] for a in attempts],
        "latency_s": run["latency_s"],
        "valid": valid, "any_attempt_valid": any_valid,
        "score": last["score"] if last else None,
        "verifier_message": last["verifier_message"] if last else None,
        "failure_stage": stage, "failure_reason": reason,
        **cut,
        "tokens_in_cut_attempts": sum(a["tokens_if_cut_attempt"] for a in attempts),
        "attempts_with_cutoff": sum(1 for a in attempts if a["cutoff_replies"]),
        "attempts_reaching_last_step_prompt": sum(1 for a in attempts if a["reached_last_step_prompt"]),
        "attempts_limit_hit": [a["limit_hit"] for a in attempts if a["limit_hit"]],
        "http_errors": sum(len(c.get("http_errors", [])) for c in calls),
        "http_error_texts": [e["error"] for c in calls for e in c.get("http_errors", [])],
        "terminal_event": run.get("terminal_type"), "terminal_code": run.get("terminal_code"),
        # What the run cost: the sum of OpenRouter's charge for each request (usage.cost of the reply,
        # else the generation endpoint's total_cost). cost_usd_catalog is the harness's own estimate
        # from the config's list prices, kept for comparison only.
        "cost_usd": sum(c.get("cost_openrouter") or 0 for c in calls),
        "cost_missing_requests": sum(1 for c in calls if c.get("cost_openrouter") is None and not c.get("error")),
        "cost_failed_requests": sum(1 for c in calls if c.get("error")),
        "cost_usd_catalog": sum(c.get("cost") or 0 for c in calls),
        "providers": sorted({c["provider"] for c in calls if c.get("provider")}),
        "providers_pinned": sorted({c["provider_pinned"] for c in calls if c.get("provider_pinned")}),
        "infra_errors": infra_errors(calls),
        "infra_affected": bool(infra_errors(calls)),
        # Left out of success and token totals when it is an infrastructure failure (PIN_RULE).
        "counted_in_results": not infra_errors(calls),
        # For the per-request infrastructure failure rate: model requests, HTTP attempts (with the
        # backend's retries), and those that failed on the provider side.
        "requests_failed_infra": sum(1 for c in calls if call_infra(c)),
        "http_attempts": len(calls) + sum(len(c.get("http_errors", [])) for c in calls),
        "http_attempts_failed_infra": sum(1 for c in calls for e in c.get("http_errors", []) if is_infra_text(e["error"])),
        "requeued_from": run.get("requeued_from"),
        "harness_diff_sha256": run.get("harness_diff_sha256"),
        "recoveries": sum(a.get("recoveries", 0) for a in attempts),
        "attempts_submitted_at_final_step": sum(1 for a in attempts if a.get("submitted_at_final_step")),
        "ledger_files": run.get("ledger_files", []),
    }


# ----------------------------------------------------------------------------------------------
# Driver
# ----------------------------------------------------------------------------------------------

def load_key() -> None:
    if os.environ.get("OPENROUTER_API_KEY"):
        return
    if not KEY_FILE.exists():
        sys.exit(f"no OPENROUTER_API_KEY and no {KEY_FILE}")
    for line in KEY_FILE.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        name, _, value = line.partition("=")
        if name.strip() == "OPENROUTER_API_KEY":
            os.environ["OPENROUTER_API_KEY"] = value.strip().strip("'\"")
    if not os.environ.get("OPENROUTER_API_KEY"):
        sys.exit(f"{KEY_FILE} sets no OPENROUTER_API_KEY")


def seatbelt_like_env() -> None:
    """Under sandbox=none NanoAgent hands the plugin process this user's real HOME (mcp's
    get_default_environment) and no uv cache, so uv reads ~/.config/uv/uv.toml and the launch check
    `uv lock --check --offline` fails. The desktop app's seatbelt sandbox (plugin/sandbox.py _seatbelt)
    instead gives every launch a fresh empty HOME/TMPDIR with UV_CACHE_DIR inside it. Give the plugin
    that same environment here; file and network confinement are not reproduced."""
    import tempfile
    from contextlib import contextmanager

    from mcp.client.stdio import get_default_environment
    from nanoagent.plugin import sandbox

    original = sandbox.launch

    @contextmanager
    def launch(argv, *, root, env, readable=(), writable=(), hosts=()):
        if sandbox._kind != "none":
            with original(argv, root=root, env=env, readable=readable, writable=writable, hosts=hosts) as launched:
                yield launched
            return
        with tempfile.TemporaryDirectory(prefix="nanoagent-sandbox-") as home:
            inside = {
                "PATH": get_default_environment()["PATH"],
                "HOME": home,
                "TMPDIR": home,
                "UV_CACHE_DIR": str(Path(home) / "uv-cache"),
                "UV_LINK_MODE": "copy",
                "UV_PYTHON_DOWNLOADS": "never",
                **env,
            }
            yield list(argv), inside

    sandbox.launch = launch


async def fill_costs(calls: list[dict[str, Any]]) -> None:
    """For a request whose reply carried no ``usage.cost``, ask OpenRouter's generation endpoint
    (GET /api/v1/generation?id=<gen id>, metadata only, no model call) for its total_cost. Done after
    the run, so it adds no time to the run itself. A request with no generation id stays missing."""
    import httpx

    todo = [c for c in calls if c.get("cost_openrouter") is None and str(c.get("id") or "").startswith("gen-")]
    if not todo:
        return
    headers = {"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"}
    async with httpx.AsyncClient(timeout=30) as client:
        for call in todo:
            for wait in (1, 3, 10):  # the generation record can lag the reply by a few seconds
                await asyncio.sleep(wait)
                try:
                    r = await client.get("https://openrouter.ai/api/v1/generation", params={"id": call["id"]}, headers=headers)
                    data = r.json().get("data") if r.status_code == 200 else None
                except Exception:  # recorded as missing, never fatal
                    data = None
                if data and data.get("total_cost") is not None:
                    call["cost_openrouter"] = float(data["total_cost"])
                    call["cost_source"] = "generation"
                    break


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def git_dirty(path: Path) -> list[str]:
    """Uncommitted changes in the repository at ``path`` (git status --porcelain; ignored files
    such as logs/raw/ and .state/ do not count). A path that is no git repository, or a repository
    without a commit, counts as dirty."""
    head = subprocess.run(["git", "-C", str(path), "rev-parse", "--verify", "HEAD"], capture_output=True, text=True)
    if head.returncode != 0:
        return ["<no commit>"]
    status = subprocess.run(["git", "-C", str(path), "status", "--porcelain"], capture_output=True, text=True)
    return status.stdout.splitlines() if status.returncode == 0 else ["<git status failed>"]


def git_head(path: Path) -> str | None:
    """The commit checked out at ``path``, or None (no repository, or no commit yet)."""
    head = subprocess.run(["git", "-C", str(path), "rev-parse", "--verify", "HEAD"], capture_output=True, text=True)
    return head.stdout.strip() if head.returncode == 0 else None


def append(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, default=str) + "\n")


async def read_sse(response: Any) -> Any:
    event_lines: list[str] = []
    async for line in response.aiter_lines():
        if line == "":
            data = "\n".join(l[5:].lstrip() for l in event_lines if l.startswith("data:"))
            event_lines = []
            if data:
                yield json.loads(data)
        elif not line.startswith(":"):
            event_lines.append(line)


async def main_async(args: argparse.Namespace) -> None:
    global RUN
    spec = json.loads(Path(args.instances).read_text())
    instances = [i for i in spec["instances"] if not args.only or any(i["id"].startswith(p) for p in args.only)]
    if args.smoke_message is None:
        missing = [i["id"] for i in instances if not i.get("message")]
        if missing:
            sys.exit(f"these instances have no message yet (Appendix B): {', '.join(missing)}")
    if not instances:
        sys.exit("no instance selected")

    harness_commit = git_head(ROOT / "harness")
    repo_commit = git_head(ROOT)
    # Code provenance of every run: both commits and whether either tree had uncommitted changes.
    dirty = {"harness": git_dirty(ROOT / "harness"), "repo": git_dirty(ROOT)}
    if any(dirty.values()) and not args.allow_dirty:
        for name, lines in dirty.items():
            for line in lines[:20]:
                print(f"uncommitted in {name}: {line}", file=sys.stderr)
        sys.exit("refusing to start: commit the harness and the working repository first (or --allow-dirty for a smoke test)")
    os.chdir(NANO)  # deploy/railway/nanoagent.yaml's relative paths are from here, as in lab.mjs
    # This server has a global uv config (~/.config/uv/uv.toml, exclude-newer) that a RUSH Lab
    # member's machine does not. NanoAgent itself must not see it either (it runs `uv` for installs).
    os.environ["UV_NO_CONFIG"] = "1"
    if args.sandbox == "none":
        seatbelt_like_env()
    load_key()
    os.environ["NANOAGENT_API_TOKEN"] = token = secrets.token_hex(16)

    import httpx
    import uvicorn
    from nanoagent.plugin.package import pack
    from nanoagent.runtime.config import load_config_args
    from nanoagent.web.app import create_app
    from nanoagent.web.config import WebConfig

    install_recorder()
    state = Path(args.state)
    workspaces = state / "agent-workspaces"
    for folder in (workspaces, state / "nanoagent-installs", state / "nanoagent-uv-cache"):
        folder.mkdir(parents=True, exist_ok=True)
    for spec_ in args.pin or []:
        model_, _, provider_ = spec_.partition("=")
        PIN[model_] = provider_
    for spec_ in args.backup or []:
        model_, _, provider_ = spec_.partition("=")
        BACKUP[model_] = provider_
    # One web app per harness variant, each on its own port, identical but for the variant's flags.
    servers: dict[str, tuple[Any, Any, int]] = {}
    for variant in args.variants:
        port = free_port()
        cfg = load_config_args(WebConfig, [
            "web_cfg=deploy/railway/nanoagent.yaml",
            "host=127.0.0.1",
            f"port={port}",
            f"sandbox={args.sandbox}",
            "run_models=true",
            "include_reasoning=true",
            f"workspaces={json.dumps(str(workspaces))}",
            f"installs={json.dumps(str(state / 'nanoagent-installs'))}",
            f"uv_cache={json.dumps(str(state / 'nanoagent-uv-cache'))}",
            f"plugin_python={json.dumps(sys.executable)}",
            *VARIANTS[variant],
        ])
        app = create_app(cfg)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False, log_level="warning"))
        serving = asyncio.create_task(server.serve())
        while not server.started:
            if serving.done():
                serving.result()
            await asyncio.sleep(0.05)
        servers[variant] = (server, serving, port)

    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    # The harness changes are not committed (the user commits): record a digest of the diff too.
    harness_diff = subprocess.run(["git", "-C", str(ROOT / "harness"), "diff", "HEAD"], capture_output=True).stdout
    harness_diff_sha256 = hashlib.sha256(harness_diff).hexdigest()
    headers = {"Authorization": f"Bearer {token}"}
    clients = {
        variant: httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", headers=headers, timeout=None)
        for variant, (_server, _serving, port) in servers.items()
    }
    try:
        installed: dict[str, tuple[str, str]] = {}
        for key in sorted({i["plugin"] for i in instances}):
            root = ROOT / spec["plugins"][key]
            data = pack(root)
            sha = hashlib.sha256(data).hexdigest()
            for variant, client in clients.items():
                response = await client.put(f"/v1/installs/{sha}", content=data)
                if response.status_code != 200:
                    sys.exit(f"installing {key} ({variant}) failed: {response.status_code} {response.text[:1000]}")
            installed[key] = (sha, git_head(root), bool(git_dirty(root)))
            print(f"installed {key} {sha[:12]} ({installed[key][1][:7]})", flush=True)

        trials = range(args.first_trial, args.first_trial + args.trials)
        pairs = [(inst, model, trial) for trial in trials for inst in instances for model in args.models]
        rng = random.Random(args.seed + args.first_trial)
        rng.shuffle(pairs)  # interleave models and instances in time
        pairs.sort(key=lambda c: c[2])  # but finish every trial-1 cell before any trial-2 cell
        # Each (instance, model, trial) runs once per variant, back to back in a random order, so
        # the variants alternate in time and meet the same API conditions.
        cells: list[tuple[Any, ...]] = []
        infra_count: dict[tuple[str, str, int, str], int] = {}  # cell -> its infrastructure failures so far
        for inst, model, trial in pairs:
            order = list(args.variants)
            rng.shuffle(order)
            cells += [(inst, model, trial, variant, None) for variant in order]
        if args.resume:
            # Skip every cell that already has a run line (a run's line is written last, so a run
            # killed midway has none and runs again; its partial calls/attempts lines are ignored by
            # analysis/derive.py). A finished infrastructure-affected failure that was never re-run
            # is queued again at the end, as PIN_RULE says.
            done_path = out / f"{args.tag}.runs.jsonl"
            done = [json.loads(line) for line in open(done_path)] if done_path.exists() else []
            by_key = {(i["id"], m, t, v): i for i, m, t, v, _ in cells}
            last_run: dict[tuple, str] = {}
            completed: set[tuple] = set()
            # A run's infrastructure status is re-derived from its recorded calls under the current
            # INFRA_MARKERS, so a provider-side error the markers missed at run time is re-run too
            # (analysis/derive.py applies the same rule to logs/jsonl).
            reclassified = infra_runs_from_calls(out / f"{args.tag}.calls.jsonl")
            for r in done:
                key = (r["instance"], r["model"], r["trial"], r["harness_variant"])
                last_run[key] = r["run_id"]
                if r.get("infra_affected") or r["run_id"] in reclassified:
                    infra_count[key] = infra_count.get(key, 0) + 1
                else:
                    completed.add(key)
            # Done: a counted run, or MAX_INFRA_PER_CELL infrastructure failures (skipped).
            finished = completed | {k for k, n in infra_count.items() if n >= MAX_INFRA_PER_CELL}
            started = set(last_run)
            cells = [c for c in cells if (c[0]["id"], c[1], c[2], c[3]) not in started]
            # Cells whose runs so far were all infrastructure failures go again, at the end.
            for key in last_run:
                if key not in finished and key in by_key:
                    cells.append((by_key[key], key[1], key[2], key[3], last_run[key]))
            print(f"resume: {len(done)} runs already in {done_path.name}; {len(cells)} to go", flush=True)
            if PIN and (out / f"{args.tag}.pins.jsonl").exists():
                for line in open(out / f"{args.tag}.pins.jsonl"):
                    event = json.loads(line)
                    if event["event"] == "switch":  # a switch to the backup stays in force
                        PIN[event["model"]] = event["to"]
        print(f"{len(cells)} runs; variants {args.variants}; pins {PIN or 'none'} (backups {BACKUP or 'none'})", flush=True)
        if PIN:
            append(out / f"{args.tag}.pins.jsonl", {"utc": _now(), "event": "resume" if args.resume else "start", "pins": dict(PIN), "backups": dict(BACKUP), "rule": PIN_RULE})
        infra_since: dict[str, float] = {}  # model -> monotonic time its unbroken run of infra-affected runs began
        n = 0
        while cells:
            inst, model, trial, variant, requeued_from = cells.pop(0)
            n += 1
            client = clients[variant]
            run_id = uuid.uuid4().hex
            folder = workspaces / run_id
            if folder.exists():
                shutil.rmtree(folder)
            folder.mkdir()
            if (folder / "ledgers").exists():
                sys.exit(f"{folder} holds ledgers before the run starts")
            sha, plugin_commit, plugin_dirty = installed[inst["plugin"]]
            message = args.smoke_message or inst["message"]
            RUN = {
                "run_id": run_id, "tag": args.tag, "model": model, "trial": trial,
                "harness_variant": variant, "harness_commit": harness_commit, "harness_dirty": bool(dirty["harness"]),
                "repo_commit": repo_commit, "repo_dirty": bool(dirty["repo"]), "plugin_dirty": plugin_dirty,
                "harness_diff_sha256": harness_diff_sha256, "requeued_from": requeued_from,
                "plugin_commit": plugin_commit, "plugin_sha256": sha,
                "started_utc": _now(), "calls": [], "attempts": [], "outer_agents": [],
                "workspace": folder, "snapshots": out / "workspaces" / run_id,
            }
            body = {"input": message, "messages": [], "model": {"provider": "openrouter", "model": model}}
            events_path = out / "events" / f"{run_id}.jsonl"
            append(events_path, {"type": "request", "utc": _now(), "instance": inst["id"], "body": body})
            t0 = time.monotonic()
            try:
                async with client.stream("POST", f"/v1/workspaces/{run_id}/installs/{sha}/runs", json=body) as response:
                    if response.status_code != 200:
                        RUN.update(terminal_type="error", terminal_code=f"http_{response.status_code}",
                                   terminal_error=(await response.aread()).decode()[:2000])
                    else:
                        async for event in read_sse(response):
                            kind = event.get("type")
                            if kind == "delta" or (kind == "graph" and "patch" in event):
                                continue
                            append(events_path, {"utc": _now(), **event})
                            if kind in ("done", "error"):
                                RUN.update(terminal_type=kind, terminal_code=event.get("code"),
                                           terminal_error=event.get("error"))
            except Exception as error:  # the run is recorded, never dropped
                RUN.update(terminal_type="error", terminal_code="client_exception",
                           terminal_error=f"{type(error).__name__}: {error}\n{traceback.format_exc()[-1500:]}")
            RUN["latency_s"] = time.monotonic() - t0
            saved = out / "workspaces" / run_id
            saved.mkdir(parents=True, exist_ok=True)
            files = sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())
            (saved / "files.json").write_text(json.dumps(files, indent=1))
            if (folder / "ledgers").exists():
                shutil.copytree(folder / "ledgers", saved / "ledgers")
            RUN["ledger_files"] = [f for f in files if f.startswith("ledgers/")]
            shutil.rmtree(folder, ignore_errors=True)

            await fill_costs(RUN["calls"])
            attempts = [attempt_record(RUN, a, inst) for a in RUN["attempts"]]
            record = run_record(RUN, inst, attempts)
            for a in attempts:
                append(out / f"{args.tag}.attempts.jsonl", a)
            for call in RUN["calls"]:
                append(out / f"{args.tag}.calls.jsonl", {"tag": args.tag, "model_run": model, "harness_variant": variant,
                                                         "infra_failed": call_infra(call), **call})
            for agent in RUN["outer_agents"]:
                append(events_path, {"type": "recorder.outer_agent", **agent})
            for a in RUN["attempts"]:
                append(events_path, {"type": "recorder.inner_agent", "attempt_index": a["attempt_index"], **(a.get("agent") or {})})
            append(out / f"{args.tag}.runs.jsonl", record)
            print(
                f"[{n}/{n + len(cells)}] {inst['id']} {model} t{trial} {variant}: valid={record['valid']} "
                f"attempts={record['attempts']} cut={record['cutoff_replies']} rec={record['recoveries']} "
                f"tokens={record['total_tokens']} ${record['cost_usd']:.4f} {record['latency_s']:.0f}s {record['failure_reason'] or ''}"
                f"{' INFRA' if record['infra_affected'] else ''}",
                flush=True,
            )
            # PIN_RULE: an infrastructure failure is not counted and its cell goes again at the end,
            # up to MAX_INFRA_PER_CELL times; after an hour of nothing but infrastructure failures the
            # model switches to its backup provider, or the matrix stops if it has none.
            cell_key = (inst["id"], model, trial, variant)
            RUN = None
            if record["infra_affected"]:
                infra_count[cell_key] = infra_count.get(cell_key, 0) + 1
                if infra_count[cell_key] < MAX_INFRA_PER_CELL:
                    cells.append((inst, model, trial, variant, run_id))
                else:
                    append(out / f"{args.tag}.pins.jsonl", {"utc": _now(), "event": "cell_skipped", "cell": list(cell_key),
                                                            "infra_failures": infra_count[cell_key], "last_run": run_id})
                    print(f"CELL SKIPPED after {MAX_INFRA_PER_CELL} infrastructure failures: {cell_key}", flush=True)
                infra_since.setdefault(model, time.monotonic())
                if PIN.get(model) and time.monotonic() - infra_since[model] >= OUTAGE_SECONDS:
                    if BACKUP.get(model) and PIN[model] != BACKUP[model]:
                        append(out / f"{args.tag}.pins.jsonl", {"utc": _now(), "event": "switch", "model": model,
                                                                "from": PIN[model], "to": BACKUP[model], "after_run": run_id})
                        print(f"PIN SWITCH {model}: {PIN[model]} -> {BACKUP[model]}", flush=True)
                        PIN[model] = BACKUP[model]
                        infra_since.pop(model)
                    else:
                        append(out / f"{args.tag}.pins.jsonl", {"utc": _now(), "event": "stop", "model": model,
                                                                "provider": PIN[model], "after_run": run_id})
                        print(f"STOPPING: {model} on {PIN[model]} has failed on the provider side for an hour and has no backup; "
                              f"resume with --resume after deciding", flush=True)
                        break
            else:
                infra_since.pop(model, None)
    finally:
        for client in clients.values():
            await client.aclose()
    for server, serving, _port in servers.values():
        server.should_exit = True
        await serving


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--instances", default=str(ROOT / "scripts" / "instances.json"))
    parser.add_argument("--only", nargs="*", help="instance id prefixes to run (default: all)")
    parser.add_argument("--models", nargs="+", required=True, help="OpenRouter model ids")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--first-trial", type=int, default=1, help="number of the first trial (to continue a matrix)")
    parser.add_argument("--tag", required=True, help="output file prefix, e.g. task0")
    parser.add_argument("--out", default="logs/raw")
    parser.add_argument("--seed", type=int, default=580)
    parser.add_argument("--sandbox", default="none", choices=["bwrap", "none"],
                        help="none: this machine's bwrap lacks --clearenv; the sandbox confines the plugin process only")
    parser.add_argument("--state", default=str(DEFAULT_STATE), help="installs, uv cache and scratch workspaces")
    parser.add_argument("--variants", nargs="+", default=[HARNESS_VARIANT_BASELINE], choices=sorted(VARIANTS),
                        help="harness variants to run, each cell once per variant, interleaved")
    parser.add_argument("--resume", action="store_true",
                        help="skip the cells that already have a line in <tag>.runs.jsonl (same arguments otherwise)")
    parser.add_argument("--allow-dirty", action="store_true",
                        help="start although the harness or this repository has uncommitted changes (smoke tests only)")
    parser.add_argument("--pin", nargs="*", metavar="MODEL=PROVIDER", help="route each model to one OpenRouter provider")
    parser.add_argument("--backup", nargs="*", metavar="MODEL=PROVIDER", help="the provider a pin switches to (PIN_RULE)")
    parser.add_argument("--smoke-message", default=None,
                        help="use this message instead of the instances' (smoke tests only; write them to another --out)")
    args = parser.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
