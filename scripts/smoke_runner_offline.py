#!/usr/bin/env python
"""Offline smoke test of scripts/run_matrix.py: the real web app, plugins and recorder, no API.

The OpenAI client's chat-completions call is replaced by a scripted fake, so nothing leaves this
machine and no key is read. It runs one instance x two models x the given variants and checks
what the recorder wrote: each variant ran, requests carry the provider pin, the cap-aware task
agent recovered from cut-off replies and reached a submit-only last step, and the failure
classes come out as designed ((a) in the baseline, (d) for a submit cut off on the last step).

    harness/nanoagent/.venv/bin/python scripts/smoke_runner_offline.py [--out DIR]

Fake policy: the outer agent calls the task once with the instance's own arguments, then answers.
The task agent's replies are all cut off at 2,048 tokens with no tool call, except on a
submit-only last step, where model "deepseek" submits an empty result and model "gpt-oss" is cut
off inside its submit call.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MODELS = ["deepseek/deepseek-v4-flash-0731", "openai/gpt-oss-120b"]
PINS = {"deepseek/deepseek-v4-flash-0731": "Baidu", "openai/gpt-oss-120b": "Crusoe"}
INSTANCE = "yi10_1/edge-cases-0.90"
SEEN: list[dict[str, Any]] = []


def scripted(kwargs: dict[str, Any], arguments: dict[str, Any], task: str) -> dict[str, Any]:
    names = [t["function"]["name"] for t in kwargs.get("tools") or []]
    tool_msgs = [m for m in kwargs["messages"] if m.get("role") == "tool"]
    if "submit" not in names:  # the outer agent
        if not tool_msgs:
            return {"calls": [("outer-1", task, json.dumps(arguments))]}
        return {"text": "done"}
    if names == ["submit"]:
        if kwargs["model"].startswith("deepseek"):
            return {"calls": [(f"s{len(SEEN)}", "submit", '{"pairs": []}')]}
        return {"calls": [(f"s{len(SEEN)}", "submit", '{"pairs": [{"a": "x", "b"')], "completion": 2048, "finish": "tool_calls"}
    return {"reasoning": "Let me plan every rank range first. " * 200, "completion": 2048, "finish": "length"}


class FakeStream:
    def __init__(self, chunks: list[Any]) -> None:
        self._chunks = chunks

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for chunk in self._chunks:
            yield chunk

    async def close(self) -> None:
        pass


def build(kwargs: dict[str, Any], reply: dict[str, Any]) -> Any:
    from openai.types.chat import ChatCompletion, ChatCompletionChunk

    provider = ((kwargs.get("extra_body") or {}).get("provider") or {}).get("order", ["unpinned"])[0]
    completion = reply.get("completion", 40)
    usage = {"prompt_tokens": 1000, "completion_tokens": completion, "total_tokens": 1000 + completion,
             "prompt_tokens_details": {"cached_tokens": 600}, "cost": 1e-6 * completion, "is_byok": False}
    finish = reply.get("finish", "tool_calls" if reply.get("calls") else "stop")
    calls = [{"index": i, "id": c[0], "type": "function", "function": {"name": c[1], "arguments": c[2]}}
             for i, c in enumerate(reply.get("calls", []))]
    base = {"id": "fake", "created": 0, "model": kwargs["model"], "provider": provider}
    if kwargs.get("stream"):
        chunks = []
        if reply.get("reasoning"):
            chunks.append({"delta": {"reasoning": reply["reasoning"]}})
        if reply.get("text"):
            chunks.append({"delta": {"content": reply["text"]}})
        if calls:
            chunks.append({"delta": {"tool_calls": calls}})
        out = [ChatCompletionChunk.model_validate({**base, "object": "chat.completion.chunk",
                                                   "choices": [{"index": 0, **c, "finish_reason": None}]}) for c in chunks]
        out.append(ChatCompletionChunk.model_validate({**base, "object": "chat.completion.chunk",
                                                       "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}))
        out.append(ChatCompletionChunk.model_validate({**base, "object": "chat.completion.chunk", "choices": [], "usage": usage}))
        return FakeStream(out)
    message = {"role": "assistant", "content": reply.get("text"), "reasoning": reply.get("reasoning"),
               "tool_calls": [{k: v for k, v in c.items() if k != "index"} for c in calls] or None}
    return ChatCompletion.model_validate({**base, "object": "chat.completion",
                                          "choices": [{"index": 0, "message": message, "finish_reason": finish}], "usage": usage})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", default=None)
    parser.add_argument("--variants", nargs="+", default=["baseline", "cap_aware"])
    parser.add_argument("--resume", action="store_true", help="pass --resume to run_matrix (re-run into the same --out)")
    parser.add_argument("--infra", choices=["none", "first", "midrun", "always"], default="none",
                        help="provider failures to inject for gpt-oss (PIN_RULE): first = its first request and retries "
                             "fail with HTTP 503; midrun = its 3rd task-agent request and retries fail with an upstream "
                             "429; always = every gpt-oss request fails (each cell is skipped after 3 tries)")
    args = parser.parse_args()
    out = Path(args.out or tempfile.mkdtemp(prefix="smoke-runner-"))

    os.environ["OPENROUTER_API_KEY"] = "offline-smoke-no-key"  # run_matrix.load_key then reads no file
    spec = importlib.util.spec_from_file_location("run_matrix", ROOT / "scripts" / "run_matrix.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    instance = next(i for i in json.loads((ROOT / "scripts" / "instances.json").read_text())["instances"] if i["id"] == INSTANCE)

    from openai.resources.chat.completions import AsyncCompletions

    state = {"left": 3 if args.infra == "first" else 0, "inner": 0}

    async def create(self, **kwargs):
        import httpx
        import openai

        if kwargs["model"].startswith("openai"):
            inner = "submit" in [t["function"]["name"] for t in kwargs.get("tools") or []]
            if inner and args.infra == "midrun":
                state["inner"] += 1
                if state["inner"] in (3, 4, 5):  # the 3rd request and the backend's 2 retries
                    raise openai.RateLimitError(
                        "Error code: 429 - {'error': {'message': 'Provider returned error', 'metadata': {'raw': "
                        "'openai/gpt-oss-120b is temporarily rate-limited upstream.'}}}",
                        response=httpx.Response(429, request=httpx.Request("POST", "http://fake")), body=None)
            if state["left"] > 0 or args.infra == "always":
                state["left"] -= 1
                raise openai.InternalServerError("Error code: 503 - {'error': {'message': 'provider unavailable'}}",
                                                 response=httpx.Response(503, request=httpx.Request("POST", "http://fake")), body=None)
        SEEN.append({"model": kwargs["model"], "provider": (kwargs.get("extra_body") or {}).get("provider"),
                     "tools": [t["function"]["name"] for t in kwargs.get("tools") or []]})
        return build(kwargs, scripted(kwargs, instance["expected_input"], instance["task"]))

    AsyncCompletions.create = create
    namespace = argparse.Namespace(
        instances=str(ROOT / "scripts" / "instances.json"), only=[INSTANCE], models=MODELS, trials=1, first_trial=1,
        tag="smoke", out=str(out), seed=580, sandbox="none", state=str(ROOT / ".state"),
        variants=args.variants, pin=[f"{m}={p}" for m, p in PINS.items()],
        backup=["deepseek/deepseek-v4-flash-0731=Cohere", "openai/gpt-oss-120b=Parasail"], smoke_message=None,
        resume=args.resume, allow_dirty=True,  # a smoke test of the working tree, written outside logs/
    )
    asyncio.run(runner.main_async(namespace))

    runs = [json.loads(line) for line in open(out / "smoke.runs.jsonl")]
    attempts = [json.loads(line) for line in open(out / "smoke.attempts.jsonl")]
    calls = [json.loads(line) for line in open(out / "smoke.calls.jsonl")]
    pins = [json.loads(line) for line in open(out / "smoke.pins.jsonl")]
    infra_runs = [r for r in runs if r["infra_affected"]]
    # Infrastructure failures are not counted; the behaviour checks judge the counted runs only.
    failed = {r["run_id"] for r in infra_runs}
    attempts = [a for a in attempts if a["run_id"] not in failed]
    expected_infra = {"none": 0, "first": 1, "midrun": 1, "always": 3 * len(args.variants)}[args.infra]
    expected_counted = sorted((m, v) for m in MODELS for v in args.variants
                              if not (args.infra == "always" and m.startswith("openai")))
    checks = {
        "each model x variant counted once (none for a skipped cell)":
            sorted((r["model"], r["harness_variant"]) for r in runs if r["counted_in_results"]) == expected_counted,
        f"infrastructure failures as injected ({args.infra}: {expected_infra})": len(infra_runs) == expected_infra
            and all(not r["counted_in_results"] and r["requests_failed_infra"] >= 1 for r in infra_runs)
            and all(r["model"].startswith("openai") for r in infra_runs),
        "each infrastructure failure re-run from the end, up to 3 per cell": all(
            any(x["requeued_from"] == r["run_id"] for x in runs) for r in infra_runs
            if sum(1 for y in infra_runs if (y["instance"], y["model"], y["harness_variant"]) == (r["instance"], r["model"], r["harness_variant"])) < 3),
        "skipped cells logged after 3 failures": sum(1 for e in pins if e["event"] == "cell_skipped")
            == (len(args.variants) if args.infra == "always" else 0),
        "mid-run failure: the run had done work before it": args.infra != "midrun"
            or all(r["total_tokens"] > 0 and r["attempts"] >= 1 for r in infra_runs),
        "per-request infra counts": all(r["http_attempts_failed_infra"] == 3 * r["requests_failed_infra"] for r in infra_runs)
            and all(c["infra_failed"] == bool(c.get("error")) for c in calls),
        "every request carried its model's pin, fallbacks off": all(
            s["provider"] == {"order": [PINS[s["model"]]], "allow_fallbacks": False} for s in SEEN),
        "recorded pins": all(r["providers_pinned"] == [PINS[r["model"]]] for r in runs),
        "baseline task agent: one cut-off reply, failure (a)": all(
            a["failure_reason"] == "cut_off_without_tool_call" and a["model_requests"] == 1 and a["recoveries"] == 0
            for a in attempts if a["harness_variant"] == "baseline"),
        "cap_aware: 5 recoveries then a submit-only last step": all(
            a["recoveries"] == 5 and a["reached_final_submit_step"]
            for a in attempts if a["harness_variant"] == "cap_aware"),
        "cap_aware last request offered only submit": all(
            c["tools_offered"] == ["submit"] for c in calls
            if c["scope"] == "inner" and c.get("final_submit_step")) and any(c.get("final_submit_step") for c in calls),
        "cap_aware deepseek: submitted at the last step, verifier ran": all(
            a["submitted_at_final_step"] and a["outcome"] in ("valid", "invalid")
            for a in attempts if a["harness_variant"] == "cap_aware" and a["model"].startswith("deepseek")),
        "cap_aware gpt-oss: cut off inside the final submit, failure (d)": all(
            a["failure_reason"] == "cut_off_in_final_submit" and not a["submitted_at_final_step"]
            for a in attempts if a["harness_variant"] == "cap_aware" and a["model"].startswith("openai")),
        "later_attempts_in_run recorded": all("later_attempts_in_run" in a for a in attempts),
        "cost = sum of each reply's usage.cost, none missing": all(
            r["cost_missing_requests"] == 0 and abs(r["cost_usd"] - sum(
                c["cost_openrouter"] for c in calls if c["run_id"] == r["run_id"])) < 1e-12
            and r["cost_usd"] == sum(1e-6 * (c["usage"]["completion_tokens"]) for c in calls if c["run_id"] == r["run_id"])
            for r in runs if not r["infra_affected"]),
        "every re-run points at an infrastructure failure": all(
            any(x["run_id"] == r["requeued_from"] and x["infra_affected"] for x in runs) for r in runs if r["requeued_from"]),
    }
    for name, ok in checks.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    for a in attempts:
        print(f"  {a['model'][:12]:12} {a['harness_variant']:10} requests={a['model_requests']} recoveries={a['recoveries']} "
              f"outcome={a['outcome']} failure={a['failure_reason']} final_submit={a['submitted_at_final_step']} "
              f"later={a['later_attempts_in_run']} verifier={a['verifier_message']!r:.80}")
    print(f"logs in {out}")
    sys.exit(0 if all(checks.values()) else 1)


if __name__ == "__main__":
    main()
