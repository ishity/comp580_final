"""Task 0 (baseline) tables for Checkpoint B, from logs/jsonl/ only (see analysis/derive.py).

    python3 analysis/task0_summary.py [--tag task0]
writes analysis/tables/<tag>.summary.md (and prints it).

Definitions (also stated in the output):
* A reply is cut off when its completion tokens reach the request's max_tokens (2048) or the
  provider says finish_reason "length". Some providers report "tool_calls" for a reply that hit the
  cap inside a tool call, so finish_reason alone undercounts. Recomputed here from calls.jsonl for
  every trial; the trial-1 `cutoff_*` fields in runs/attempts.jsonl used finish_reason only.
* A failed inner attempt's cause:
    (a) cut-off: the attempt ended on a cut-off reply without a tool call;
    (b) last step: it reached the last-step prompt (step max_steps, "do not call tools") and
        ended without calling submit;
    (c) other: everything else (submitted but verifier invalid, stopped before the last step
        without submitting, refused task input, limits).
* A failed run's cause: (a) if any of its attempts failed by (a), else (b) if any by (b), else (c).
"""

from __future__ import annotations

import argparse
import collections
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JSONL = ROOT / "logs" / "jsonl"  # written by analysis/derive.py; nothing else is read
SHORT = {"deepseek/deepseek-v4-flash-0731": "DeepSeek V4 Flash", "openai/gpt-oss-120b": "gpt-oss-120b"}
CAP = 2048


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in open(path)] if path.exists() else []


def is_cut(call: dict) -> bool:
    usage = call.get("usage") or {}
    return call.get("finish_reason") == "length" or usage.get("completion_tokens", 0) >= (call.get("max_tokens") or CAP)


def mean_sd(values: list[float], fmt: str = "{:.0f}") -> str:
    if not values:
        return "-"
    if len(values) == 1:
        return fmt.format(values[0])
    return f"{fmt.format(statistics.mean(values))} ± {fmt.format(statistics.stdev(values))}"


def mean_range(values: list[float], fmt: str = "{:.0f}") -> str:
    if not values:
        return "-"
    return f"{fmt.format(statistics.mean(values))} ({fmt.format(min(values))}-{fmt.format(max(values))})"


def table(header: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def attempt_cause(a: dict) -> str | None:
    if a.get("valid"):
        return None
    reason = a.get("failure_reason") or ""
    if reason == "cut_off_without_tool_call":
        return "a"
    if not a.get("submitted") and a.get("reached_last_step_prompt") and reason == "stopped_without_submit":
        return "b"
    return "c"


def c_subtype(a: dict) -> str:
    reason = a.get("failure_reason") or ""
    if reason == "verifier_invalid":
        return "submitted, verifier invalid"
    if reason == "stopped_without_submit":
        return "stopped before last step"
    if "does not declare: submit" in (a.get("exception") or ""):
        return "outer added submit: true"
    if reason.startswith("limit"):
        return reason
    return reason or "unknown"


def budget_use(ledger: dict | None) -> str | None:
    """How much of each budget the run's final ledger spent, as used/budget (logs/jsonl/<tag>.ledgers.jsonl)."""
    if ledger is None or "why" in ledger:
        return None
    if ledger["task"] in ("find-similar-pairs",):
        return f"{ledger['used']}/{ledger['budget']}"
    if ledger["task"] == "find-frequent-pairs":
        return f"mem {ledger['memory_used']}/{ledger['memory_budget']}, q {ledger['queries_used']}/{ledger['query_budget']}"
    if ledger["task"] == "find-concept-gaps":
        return f"{ledger['used']}/{ledger['cost_budget']}"
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", default="task0")
    args = parser.parse_args()
    runs = load(JSONL / f"{args.tag}.runs.jsonl")
    attempts = load(JSONL / f"{args.tag}.attempts.jsonl")
    calls = load(JSONL / f"{args.tag}.calls.jsonl")
    counterfactual = load(JSONL / f"{args.tag}.counterfactual.jsonl")
    ledgers = {l["run_id"]: l for l in load(JSONL / f"{args.tag}.ledgers.jsonl")}

    by_run_attempts = collections.defaultdict(list)
    for a in attempts:
        by_run_attempts[a["run_id"]].append(a)
    for v in by_run_attempts.values():
        v.sort(key=lambda a: a["attempt_index"])
    cut_calls = collections.Counter()
    cut_in_tool = collections.Counter()
    cut_attempts = set()
    for c in calls:
        if is_cut(c):
            cut_calls[c["run_id"]] += 1
            if c.get("n_tool_calls"):
                cut_in_tool[c["run_id"]] += 1
            if c.get("attempt_index") is not None:
                cut_attempts.add((c["run_id"], c["attempt_index"]))
    changed_input_passes = []
    for r in runs:
        ra = by_run_attempts[r["run_id"]]
        # A run is a success only when a valid attempt ran on the instance's own inputs: the outer
        # agent sometimes re-calls the task with other values (e.g. a larger budget).
        strict = any(a.get("valid") and a.get("arguments_match_expected") for a in ra)
        if r["valid"] and not strict:
            changed_input_passes.append(r)
        r["valid"] = strict
        r["_cut"] = cut_calls[r["run_id"]]
        r["_cut_in_tool"] = cut_in_tool[r["run_id"]]
        r["_tok_cut_att"] = sum(a["total_tokens"] for a in ra if (a["run_id"], a["attempt_index"]) in cut_attempts)
        causes = [attempt_cause(a) for a in ra]
        r["_cause"] = None if r["valid"] else ("a" if "a" in causes else "b" if "b" in causes else "c")
        r["_budget"] = budget_use(ledgers.get(r["run_id"]))

    models = [m for m in SHORT if any(r["model"] == m for r in runs)]
    plugins = sorted({r["plugin"] for r in runs})
    trials = sorted({r["trial"] for r in runs})
    out = [f"# Task 0 baseline summary ({args.tag})", "",
           f"{len(runs)} runs, {len(attempts)} inner attempts, {len(calls)} model requests; trials {trials}.",
           "Cut-off = completion tokens >= 2048 or finish_reason length (recomputed from calls.jsonl).",
           "Success = some attempt passed the verifier on the instance's own inputs. Runs that passed only on inputs the outer agent changed: "
           + (", ".join(f"{r['instance']} {SHORT[r['model']]} trial {r['trial']}" for r in changed_input_passes) or "none") + ".", ""]

    # 1. Per plugin x model, mean and spread across trials.
    out += ["## 1. Per task and model (mean ± std across trials; each trial's value is over that task's instances)", ""]
    rows = []
    for p in plugins:
        for m in models:
            rr = [r for r in runs if r["plugin"] == p and r["model"] == m]
            if not rr:
                continue
            per_trial = collections.defaultdict(list)
            for r in rr:
                per_trial[r["trial"]].append(r)
            sr = [sum(x["valid"] for x in v) / len(v) for v in per_trial.values()]
            tok = [statistics.mean(x["total_tokens"] for x in v) for v in per_trial.values()]
            lat = [statistics.mean(x["latency_s"] for x in v) for v in per_trial.values()]
            cut = [statistics.mean(x["_cut"] for x in v) for v in per_trial.values()]
            tcut = [sum(x["_tok_cut_att"] for x in v) / sum(x["total_tokens"] for x in v) for v in per_trial.values()]
            rows.append([p, SHORT[m], f"{sum(x['valid'] for x in rr)}/{len(rr)}", mean_sd(sr, "{:.2f}"), mean_sd(tok), mean_sd(lat, "{:.0f}s"),
                         mean_sd(cut, "{:.1f}"), mean_sd(tcut, "{:.0%}"), mean_sd([statistics.mean(x["attempts"] for x in v) for v in per_trial.values()], "{:.1f}")])
    out += [table(["task", "model", "valid", "success rate", "tokens/run", "latency/run", "cut replies/run", "share of tokens in cut attempts", "attempts/run"], rows), ""]

    # 2. Per instance x model.
    out += ["## 2. Per instance and model (mean (min-max) over trials)", ""]
    rows = []
    for inst in sorted({r["instance"] for r in runs}):
        for m in models:
            rr = sorted([r for r in runs if r["instance"] == inst and r["model"] == m], key=lambda r: r["trial"])
            if not rr:
                continue
            scores = [r["score"] for r in rr if r["score"] is not None]
            rows.append([inst, SHORT[m], "".join("Y" if r["valid"] else "n" for r in rr), mean_range([r["total_tokens"] for r in rr]),
                         mean_range([r["latency_s"] for r in rr], "{:.0f}"), mean_range([r["attempts"] for r in rr], "{:.1f}"),
                         sum(r["_cut"] for r in rr), sum(r["_cut_in_tool"] for r in rr), mean_range([r["_tok_cut_att"] for r in rr]),
                         "/".join(f"{s:.3f}" for s in scores) or "-", "; ".join(r["_budget"] or "-" for r in rr),
                         ",".join(r["_cause"] or "-" for r in rr)])
    out += [table(["instance", "model", "valid by trial", "tokens", "latency s", "attempts", "cut replies", "of them in tool call", "tokens in cut attempts", "scores", "budget used (final ledger)", "fail cause"], rows), ""]

    # 3. Failure causes.
    out += ["## 3. Failure causes", "",
            "(a) cut-off without tool call; (b) reached the last-step prompt without submit; (c) other. Run cause: (a) if any attempt (a), else (b) if any (b), else (c).", ""]
    rows = []
    for m in models:
        for p in plugins + ["all"]:
            rr = [r for r in runs if r["model"] == m and (p == "all" or r["plugin"] == p)]
            aa = [a for a in attempts if a["model"] == m and (p == "all" or a["plugin"] == p)]
            if not rr:
                continue
            rc = collections.Counter(r["_cause"] for r in rr if not r["valid"])
            ac = collections.Counter(attempt_cause(a) for a in aa if not a.get("valid"))
            sub = collections.Counter(c_subtype(a) for a in aa if attempt_cause(a) == "c")
            rows.append([SHORT[m], p, f"{sum(not r['valid'] for r in rr)}/{len(rr)}", rc["a"], rc["b"], rc["c"],
                         f"{sum(1 for a in aa if not a.get('valid'))}/{len(aa)}", ac["a"], ac["b"], ac["c"],
                         ", ".join(f"{k} {v}" for k, v in sub.most_common()) or "-"])
    out += [table(["model", "task", "failed runs", "run (a)", "run (b)", "run (c)", "failed attempts", "att (a)", "att (b)", "att (c)", "(c) attempts by kind"], rows), ""]

    # 4. (b) counterfactual.
    out += ["## 4. (b) attempts: what was submittable at the last step", "",
            "Submission = every qualifying item the ledger records at the end of the attempt (what the instructions say to submit), scored by the plugin's own verifier against the pinned reference (analysis/counterfactual_submit.py). Only the yi10 budget tasks keep such a ledger.", ""]
    cf = {(c["run_id"], c["attempt_index"]): c for c in counterfactual}
    rows, detail = [], []
    for m in models:
        for p in plugins:
            bb = [a for a in attempts if a["model"] == m and a["plugin"] == p and attempt_cause(a) == "b"]
            if not bb:
                continue
            est = [cf.get((a["run_id"], a["attempt_index"])) for a in bb]
            ok = [e for e in est if e and e.get("estimable") and "not saved" not in (e.get("message") or "")]
            rows.append([SHORT[m], p, len(bb), len(ok), sum(e["valid"] for e in ok), mean_range([e["score"] for e in ok], "{:.3f}") if ok else "-"])
            for a, e in zip(bb, est):
                detail.append([SHORT[m], a["instance"], a["trial"], a["attempt_index"], a.get("steps"),
                               (e or {}).get("submitted_pairs", "-"), (e or {}).get("valid", "-"),
                               f"{e['score']:.3f}" if e and e.get("score") is not None else "-",
                               ((e or {}).get("message") or (e or {}).get("why") or "not computed")[:90]])
    out += [table(["model", "task", "(b) attempts", "estimable", "would be valid", "score if submitted"], rows), "",
            table(["model", "instance", "trial", "attempt", "steps", "items in ledger", "valid", "score", "verifier message"], detail), ""]

    # 5. Cache.
    out += ["## 5. Cached input tokens", ""]
    rows = []
    for m in models:
        for scope in ("outer", "inner", "all"):
            cc = [c for c in calls if c.get("model_requested") == m and (scope == "all" or c["scope"] == scope) and c.get("usage")]
            p_ = sum(c["usage"].get("prompt_tokens", 0) for c in cc)
            k_ = sum(c["usage"].get("cached_tokens", 0) for c in cc)
            rows.append([SHORT[m], scope, len(cc), p_, k_, f"{k_ / p_:.0%}" if p_ else "-"])
    out += [table(["model", "scope", "requests", "input tokens", "cached", "cached share"], rows), ""]
    rows = []
    for m in models:
        prov = collections.defaultdict(lambda: [0, 0, 0])
        for c in calls:
            if c.get("model_requested") == m and c.get("usage"):
                v = prov[c.get("provider") or "?"]
                v[0] += 1
                v[1] += c["usage"].get("prompt_tokens", 0)
                v[2] += c["usage"].get("cached_tokens", 0)
        for name, (n, p_, k_) in sorted(prov.items(), key=lambda kv: -kv[1][1]):
            rows.append([SHORT[m], name, n, p_, f"{k_ / p_:.0%}" if p_ else "-"])
    out += ["By provider (OpenRouter routes each request; caching is per provider):", "",
            table(["model", "provider", "requests", "input tokens", "cached share"], rows), ""]

    # 6. Outer agent re-calling a task with an invented submit argument.
    out += ["## 6. Outer agent re-called the task with `submit: true` (refused as invalid input)", ""]
    rows = []
    for m in models:
        hits = [a for a in attempts if a["model"] == m and "does not declare: submit" in (a.get("exception") or "")]
        for a in hits:
            ra = by_run_attempts[a["run_id"]]
            after = [x for x in ra if x["attempt_index"] > a["attempt_index"]]
            run = next(r for r in runs if r["run_id"] == a["run_id"])
            prev = [x for x in ra if x["attempt_index"] < a["attempt_index"]]
            rows.append([SHORT[m], a["instance"], a["trial"], a["attempt_index"], prev[-1]["failure_reason"] if prev else "-",
                         "/".join(x["failure_reason"] or "valid" for x in after) or "(run ended)", "valid" if run["valid"] else "invalid"])
    counts = {SHORT[m]: (sum(1 for a in attempts if a["model"] == m and "does not declare: submit" in (a.get("exception") or "")),
                         len({a["run_id"] for a in attempts if a["model"] == m and "does not declare: submit" in (a.get("exception") or "")})) for m in models}
    out += [", ".join(f"{k}: {v[0]} times in {v[1]} runs" for k, v in counts.items()), "",
            table(["model", "instance", "trial", "attempt", "attempt before", "attempts after", "run"], rows), ""]

    # 7. Token breakdown.
    out += ["## 7. Where tokens go", ""]
    rows = []
    for m in models:
        cc = [c for c in calls if c.get("model_requested") == m]
        ch = collections.Counter()
        for c in cc:
            ch.update(c.get("request_chars") or {})
        total_in = sum(ch.values())
        oc = collections.Counter()
        for c in cc:
            oc["reasoning"] += c.get("reasoning_chars") or 0
            oc["content"] += c.get("content_chars") or 0
            oc["tool call arguments"] += sum(len(t["arguments"]) if isinstance(t["arguments"], str) else len(json.dumps(t["arguments"])) for t in c.get("tool_calls") or [])
        total_out = sum(oc.values())
        comp = sum((c.get("usage") or {}).get("completion_tokens", 0) for c in cc)
        comp_cut = sum((c.get("usage") or {}).get("completion_tokens", 0) for c in cc if is_cut(c))
        rows.append([SHORT[m], ", ".join(f"{k} {v / total_in:.0%}" for k, v in ch.most_common()),
                     ", ".join(f"{k} {v / total_out:.0%}" for k, v in oc.most_common()), f"{comp_cut}/{comp} ({comp_cut / comp:.0%})"])
    out += [table(["model", "input characters", "output characters", "output tokens in cut replies"], rows), ""]

    text = "\n".join(out)
    path = ROOT / "analysis" / "tables" / f"{args.tag}.summary.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
