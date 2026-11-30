"""Probe: does each OpenRouter provider honor a submit-only last step?

For each (model, provider), send a realistic last-step transcript (yi10_1's real instructions, one
earlier tool call and its result) three ways, after one warm-up request with the full tool list:
  A  tools = [submit] only
  B  all tools, tool_choice = {"type": "function", "function": {"name": "submit"}}
  C  tools = [submit] only, tool_choice = "required"
and record whether the reply calls submit with valid JSON, the provider that served it, and the
cached prompt tokens (does withdrawing tools cost the prompt cache?).

Settings as the experiment: temperature 0, max_tokens 2048, provider pinned with
allow_fallbacks false and require_parameters true. Writes logs/probe/tool_choice.jsonl.
    harness/nanoagent/.venv/bin/python scripts/probe_tool_choice.py
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
PROVIDERS = {
    "deepseek/deepseek-v4-flash-0731": ["Cohere", "DigitalOcean", "Baidu", "Wafer", "Venice", "Nebius"],
    "openai/gpt-oss-120b": ["BaseTen", "AkashML", "Amazon Bedrock", "Crusoe", "Parasail", "CoreWeave"],
}
LAST = "This is the last step. Only submit is available."


def key() -> str:
    for line in Path("~/.config/openrouter.env").expanduser().read_text().splitlines():
        line = line.removeprefix("export ").strip()
        if line.startswith("OPENROUTER_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"')
    raise SystemExit("no key")


def fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required, "additionalProperties": False}}}


def main() -> None:
    manifest = yaml.safe_load((ROOT / "plugins" / "COMP580_yi10_1" / "nanoagent.yaml").read_text())
    task = next(iter(next(v for k, v in manifest.items() if k.startswith("tasks")).values()))
    system = f"{task['instructions']}\n\nWhen the task is done, call submit with its result."
    pair = {"type": "object", "properties": {"a": {"type": "string"}, "b": {"type": "string"}}, "required": ["a", "b"], "additionalProperties": False}
    s = {"type": "string"}
    i = {"type": "integer"}
    submit = fn("submit", "Submit the task's result", {"pairs": {"type": "array", "items": pair}}, ["pairs"])
    tools = [
        fn("describe_dataset", "Count a bundled dataset's keywords and pairs", {"dataset": s}, ["dataset"]),
        fn("lsh_candidates", "Hash keywords with SimHash LSH and save ranked candidates", {"dataset": s, "bits_per_band": i, "bands": i}, ["dataset", "bits_per_band", "bands"]),
        fn("score_pairs", "Score a rank range of an LSH run", {"dataset": s, "run_id": s, "start_rank": i, "count": i, "threshold": s, "budget": i}, ["dataset", "run_id", "start_rank", "count", "threshold", "budget"]),
        submit,
    ]
    qualifying = [{"a": "knowledge graph completion", "b": "knowledge graph embedding"}, {"a": "few-shot learning", "b": "zero-shot learning"},
                  {"a": "autoregressive language models", "b": "large language models"}]
    base = [
        {"role": "system", "content": system},
        {"role": "user", "content": 'Run find-similar-pairs with dataset edge-cases, threshold "0.90", budget 190, min_recall "1.0".'},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "call_1", "type": "function", "function": {"name": "score_pairs", "arguments": json.dumps(
            {"dataset": "edge-cases", "run_id": "edge-cases-4x8", "start_rank": 1, "count": 190, "threshold": "0.90", "budget": 190})}}]},
        {"role": "tool", "tool_call_id": "call_1", "content": json.dumps({"qualifying": qualifying, "previously_qualifying": [], "scored": 190, "skipped": 0, "budget_remaining": 0})},
    ]
    variants = {
        "warmup": {"messages": base, "tools": tools},
        "A_submit_only": {"messages": base + [{"role": "user", "content": LAST}], "tools": [submit]},
        "B_tool_choice_named": {"messages": base + [{"role": "user", "content": LAST}], "tools": tools,
                                "tool_choice": {"type": "function", "function": {"name": "submit"}}},
        "C_submit_only_required": {"messages": base + [{"role": "user", "content": LAST}], "tools": [submit], "tool_choice": "required"},
    }
    out = ROOT / "logs" / "probe" / "tool_choice.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    headers = {"Authorization": f"Bearer {key()}"}
    with httpx.Client(timeout=120) as client, open(out, "a") as log:
        for model, providers in PROVIDERS.items():
            for provider in providers:
                for name, body in variants.items():
                    request = {"model": model, "temperature": 0.0, "max_tokens": 2048, **body,
                               "provider": {"order": [provider], "allow_fallbacks": False, "require_parameters": True}}
                    t0 = time.monotonic()
                    try:
                        r = client.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=request)
                        data = r.json()
                    except Exception as error:  # recorded, not dropped
                        data, r = {"error": str(error)}, None
                    rec = {"model": model, "provider_requested": provider, "variant": name, "http": r.status_code if r is not None else None,
                           "latency_s": round(time.monotonic() - t0, 2)}
                    if "choices" in data:
                        choice = data["choices"][0]
                        calls = choice["message"].get("tool_calls") or []
                        ok_json = []
                        for c in calls:
                            try:
                                json.loads(c["function"]["arguments"])
                                ok_json.append(True)
                            except ValueError:
                                ok_json.append(False)
                        usage = data.get("usage") or {}
                        rec.update(provider=data.get("provider"), finish_reason=choice.get("finish_reason"),
                                   tool_calls=[c["function"]["name"] for c in calls], args_json_ok=ok_json,
                                   submitted_pairs=[len(json.loads(c["function"]["arguments"]).get("pairs", [])) for c, ok in zip(calls, ok_json) if ok and c["function"]["name"] == "submit"],
                                   content=(choice["message"].get("content") or "")[:200],
                                   prompt_tokens=usage.get("prompt_tokens"), cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
                                   completion_tokens=usage.get("completion_tokens"), cost=usage.get("cost"))
                    else:
                        rec["error"] = json.dumps(data.get("error", data))[:400]
                    log.write(json.dumps(rec) + "\n")
                    log.flush()
                    print(f"{model.split('/')[1][:12]:12} {provider:15} {name:24} http={rec['http']} served={rec.get('provider')} calls={rec.get('tool_calls')} json={rec.get('args_json_ok')} n={rec.get('submitted_pairs')} cached={rec.get('cached_tokens')}/{rec.get('prompt_tokens')} {rec.get('error','')[:120]}", flush=True)


if __name__ == "__main__":
    main()
