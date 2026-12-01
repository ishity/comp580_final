"""Every table and figure of the main experiment and the ablation, from logs/jsonl/ only (see analysis/derive.py).

    harness/nanoagent/.venv/bin/python analysis/derive.py --tag main --skip-counterfactual
    harness/nanoagent/.venv/bin/python analysis/make_plots.py --tag main  # tables only (Python 3.8+, no matplotlib)
    .venv-analysis/bin/python analysis/make_plots.py --tag main  # tables and the figure (NOTES.md)
    .venv-analysis/bin/python analysis/make_plots.py --tag ablation

writes analysis/tables/<tag>.results.md (all tables) and, when matplotlib is importable,
analysis/figs/<tag>_success_tokens.png (the main plot: success rate and total tokens per success,
per task and model, one bar per harness variant). The tables need only the standard library.

Each tag is analysed on its own runs only: the ablation (4 variants run together, interleaved in
time) is never pooled with the main experiment. The ablation's results.md only compares its own
baseline with the main experiment's baseline, as a consistency check (section 11).

Definitions (fixed before the main experiment; NOTES.md):
- Counted run: not an infrastructure failure (PIN_RULE in scripts/run_matrix.py). Infrastructure
  failures are reported separately, by model and variant, and per request.
- Success: some attempt of the run is valid AND used the instance's own inputs (a pass on inputs
  the outer agent changed does not count).
- Tokens per success: all tokens of all counted runs of the cell (failed runs and cut-off attempts
  included) divided by the number of successes. Cached input tokens are reported separately.
- Cost: sum of OpenRouter's per-request charge (usage.cost).
- Failure class of a failed run, by the first that applies among its failed attempts:
  (a) cut off without a tool call, (d) cut off inside the submit-only last step,
  (b) reached the last step and ended without submitting, (c) other.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JSONL = ROOT / "logs" / "jsonl"
MODELS = {"deepseek/deepseek-v4-flash-0731": "DeepSeek V4 Flash", "openai/gpt-oss-120b": "gpt-oss-120b"}
ORDER = ["baseline", "recover_only", "submit_only", "cap_aware"]
SUBMIT_STEP = {"submit_only", "cap_aware"}  # variants with the submit-only last step
# Fixed per variant (never by order): categorical slots 1-4 of the dataviz default palette.
COLORS = {"baseline": "#257de0", "cap_aware": "#f47230", "recover_only": "#00b894", "submit_only": "#f2a600"}
LABELS = {"baseline": "baseline", "cap_aware": "cap-aware (both flags)", "recover_only": "recover only", "submit_only": "submit only"}
LONG = {"baseline": "baseline", "cap_aware": "cap-aware", "recover_only": "recover-only", "submit_only": "submit-only"}
SHORT = {"baseline": "base", "cap_aware": "cap", "recover_only": "rec", "submit_only": "sub"}
BOOT = 10000
SEED = 580


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in open(path)] if path.exists() else []


def table(header: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def mean_sd(values: list[float], fmt: str = "{:.0f}") -> str:
    if not values:
        return "-"
    if len(values) == 1:
        return fmt.format(values[0])
    return f"{fmt.format(st.mean(values))} ± {fmt.format(st.stdev(values))}"


def pct(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "-"


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value for discordant pair counts b, c."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def fisher_exact(a: int, b: int, c: int, d: int) -> float:
    """Two-sided Fisher exact test for the 2x2 table [[a, b], [c, d]] (rows: groups; columns: pass, fail)."""
    n1, n2, k = a + b, c + d, a + c
    n = n1 + n2

    def prob(x: int) -> float:
        return math.comb(n1, x) * math.comb(n2, k - x) / math.comb(n, k)

    observed = prob(a)
    lo, hi = max(0, k - n2), min(k, n1)
    return min(1.0, sum(prob(x) for x in range(lo, hi + 1) if prob(x) <= observed * (1 + 1e-9)))


def units_of(runs: list[dict], model: str, variants: list[str]) -> list[tuple[dict, ...]]:
    """One unit per (instance, trial) that has a counted run of every variant, in that order."""
    cells: dict[tuple, dict] = defaultdict(dict)
    for r in runs:
        if r["model"] == model:
            cells[(r["instance"], r["trial"])][r["harness_variant"]] = r
    return [tuple(p[v] for v in variants) for _, p in sorted(cells.items()) if all(v in p for v in variants)]


def paired_units(runs: list[dict], model: str, a: str = "baseline", b: str = "cap_aware") -> list[tuple[dict, dict]]:
    return units_of(runs, model, [a, b])


def arm(rs: list[dict]) -> tuple[float, float, float, float, float]:
    ok = sum(r["_ok"] for r in rs)
    tok = sum(r["total_tokens"] for r in rs)
    lat = sum(r["latency_s"] for r in rs)
    return 100 * ok / len(rs), tok / len(rs), tok / ok if ok else math.nan, lat / len(rs), lat / ok if ok else math.nan


def unit_stats(units: list[tuple[dict, dict]]) -> list[float]:
    """second minus first: success pp, tokens/run, tokens/success, tokens/success %, latency/run, latency/success."""
    (s0, t0, ts0, l0, ls0), (s1, t1, ts1, l1, ls1) = arm([u[0] for u in units]), arm([u[1] for u in units])
    return [s1 - s0, t1 - t0, ts1 - ts0, 100 * (ts1 / ts0 - 1), l1 - l0, ls1 - ls0]


def interaction_stats(units: list[tuple[dict, ...]]) -> list[float]:
    """Units (baseline, recover_only, submit_only, cap_aware): (cap - sub) - (rec - base) for each arm metric."""
    a = [arm([u[k] for u in units]) for k in range(4)]
    return [(a[3][j] - a[2][j]) - (a[1][j] - a[0][j]) for j in range(5)]


def bootstrap(units: list[tuple], by_instance: bool, stat=unit_stats) -> list[tuple[float, float]]:
    rng = random.Random(SEED)
    groups: dict[str, list] = defaultdict(list)
    for u in units:
        groups[u[0]["instance"]].append(u)
    keys = sorted(groups)
    samples = []
    for _ in range(BOOT):
        if by_instance:
            sample = [u for k in rng.choices(keys, k=len(keys)) for u in groups[k]]
        else:
            sample = [u for k in keys for u in rng.choices(groups[k], k=len(groups[k]))]
        samples.append(stat(sample))
    cis = []
    for j in range(len(samples[0])):
        vals = sorted(v[j] for v in samples if not math.isnan(v[j]))
        if len(vals) < 0.95 * BOOT:  # a resample without successes in one arm: ratio undefined too often
            cis.append((math.nan, math.nan))
        else:
            cis.append((vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]))
    return cis


def ci_cells(point: list[float], cis: list[tuple[float, float]], fmts: list[str]) -> list[str]:
    cells = []
    for p, (lo, hi), f in zip(point, cis, fmts):
        if math.isnan(p):
            cells.append("-")
        elif math.isnan(lo):
            cells.append(f"{f.format(p)} [n/a]")
        else:
            cells.append(f"{f.format(p)} [{f.format(lo)}, {f.format(hi)}]")
    return cells


DIFF_FMTS = ["{:+.1f}", "{:+,.0f}", "{:+,.0f}", "{:+.0f}%", "{:+.1f}", "{:+.1f}"]


def diff_row(name: str, scope: str, units: list[tuple[dict, dict]], by_instance: bool) -> list:
    if not units:
        return [name, scope, 0] + ["-"] * 6
    return [name, scope, len(units)] + ci_cells(unit_stats(units), bootstrap(units, by_instance), DIFF_FMTS)


def attempt_class(a: dict) -> str:
    reason = a.get("failure_reason") or ""
    if reason == "cut_off_without_tool_call":
        return "a"
    if reason == "cut_off_in_final_submit":
        return "d"
    if not a.get("submitted") and a.get("reached_last_step_prompt") and reason == "stopped_without_submit":
        return "b"
    return "c"


def run_class(attempts: list[dict]) -> str:
    classes = [attempt_class(a) for a in attempts if not a.get("valid")]
    for c in ("a", "d", "b"):
        if c in classes:
            return c
    return "c"


def prepare(tag: str) -> tuple[list[dict], list[dict], dict, list[dict], list[dict]]:
    runs_all = load(JSONL / f"{tag}.runs.jsonl")
    attempts = load(JSONL / f"{tag}.attempts.jsonl")
    by_run: dict[str, list[dict]] = defaultdict(list)
    for a in attempts:
        by_run[a["run_id"]].append(a)
    for r in runs_all:
        r["_ok"] = any(a.get("valid") and a.get("arguments_match_expected") for a in by_run[r["run_id"]])
        r["_timeout"] = "timed out" in f"{r.get('failure_reason')}{r.get('terminal_error')}"
        r["_attempts"] = len(by_run[r["run_id"]])
    runs = [r for r in runs_all if r.get("counted_in_results", True)]
    return runs_all, runs, by_run, load(JSONL / f"{tag}.calls.jsonl"), load(JSONL / f"{tag}.pins.jsonl")


def ended_by_forced_submit(attempts: list[dict]) -> bool:
    """The run's last attempt submitted invalidly at the submit-only last step and nothing came after."""
    return any(a.get("submitted_at_final_step") and not a.get("valid") and a.get("later_attempts_in_run") == 0 for a in attempts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--tag", default="main")
    args = parser.parse_args()
    runs_all, runs, by_run, calls, pins = prepare(args.tag)
    variants = [v for v in ORDER if any(r["harness_variant"] == v for r in runs_all)]
    others = [v for v in variants if v != "baseline"]
    multi = len(others) > 1
    trials = sorted({r["trial"] for r in runs})
    title = "Main experiment results" if args.tag == "main" else ("Ablation results" if args.tag == "ablation" else "Results")
    out: list[str] = [f"# {title} ({args.tag})", "",
                      f"{len(runs_all)} runs logged, {len(runs)} counted, trials {trials}. Generated by analysis/make_plots.py from logs/jsonl/ only.", ""]
    if multi:
        out += ["Variants: baseline (both flags off), recover-only (`recover_truncation`), submit-only (`submit_at_last_step`), "
                "cap-aware (both, `cap_aware=true`). All four variants of an (instance, model, trial) ran back to back in random order, "
                "so they share the same time window. Nothing here is pooled with the main experiment.", ""]

    # 1. Primary metrics per model x variant
    rows = []
    for m, name in MODELS.items():
        for v in variants:
            rs = [r for r in runs if r["model"] == m and r["harness_variant"] == v]
            if not rs:
                continue
            ok = sum(r["_ok"] for r in rs)
            per_trial = [100 * st.mean([r["_ok"] for r in rs if r["trial"] == t]) for t in trials if any(r["trial"] == t for r in rs)]
            tot = sum(r["total_tokens"] for r in rs)
            inp = sum(r["input_tokens"] for r in rs)
            cached = sum(r["cached_tokens"] for r in rs)
            outp = sum(r["output_tokens"] for r in rs)
            cost = sum(r.get("cost_usd") or 0 for r in rs)
            lat = [r["latency_s"] for r in rs]
            rows.append([name, v, pct(ok, len(rs)), mean_sd(per_trial, "{:.1f}"),
                         f"{tot // max(1, ok):,}", f"{inp // max(1, ok):,}", f"{cached // max(1, ok):,} ({100 * cached / max(1, inp):.0f}%)",
                         f"{outp // max(1, ok):,}", f"${cost / max(1, ok):.4f}", f"${cost:.3f}",
                         f"{st.median(lat):.0f} / {st.mean(lat):.0f}", f"{sum(lat) / max(1, ok):.0f}",
                         f"{st.mean([r['inner_requests'] + r['outer_requests'] for r in rs]):.1f}"])
    out += ["## 1. Primary metrics per model and harness", "",
            "Success: strict (valid with the instance's own inputs). Per-trial success: mean ± std over trials of the cell's success rate. "
            "Per-success columns divide the cell's totals over ALL counted runs by its number of successes. Latency: whole run, seconds.", "",
            table(["model", "harness", "success", "per-trial success %", "total tokens / success", "input / success",
                   "cached / success (share of input)", "output / success", "cost / success", "cost (all runs)",
                   "latency median / mean", "latency (all runs) / success", "requests / run"], rows), ""]

    # 2. Paired comparison per (instance, model, trial)
    out += ["## 2. Paired outcomes (same instance, model and trial)", ""]
    for v in others:
        rows = []
        for m, name in MODELS.items():
            both = [(u[0]["_ok"], u[1]["_ok"]) for u in paired_units(runs, m, "baseline", v)]
            b = sum(1 for x, y in both if x and not y)
            c = sum(1 for x, y in both if y and not x)
            rows.append([name, len(both), sum(1 for x, y in both if x and y), b, c, sum(1 for x, y in both if not x and not y),
                         f"{mcnemar_exact(b, c):.3f}"])
        if multi:
            out += [f"### {LONG[v]} vs baseline", ""]
        out += [table(["model", "pairs", "both pass", "baseline only", f"{LONG[v]} only", "neither", "exact McNemar p"], rows), ""]

    # 3. Per task
    tasks = sorted({r["task"] for r in runs})
    rows = []
    for t in tasks:
        for m, name in MODELS.items():
            row = [t, name]
            for v in variants:
                rs = [r for r in runs if r["task"] == t and r["model"] == m and r["harness_variant"] == v]
                ok = sum(r["_ok"] for r in rs)
                per_trial = [100 * st.mean([r["_ok"] for r in rs if r["trial"] == tr]) for tr in trials if any(r["trial"] == tr for r in rs)]
                row += [pct(ok, len(rs)), mean_sd(per_trial, "{:.0f}"),
                        f"{sum(r['total_tokens'] for r in rs) // max(1, ok):,}" if ok else "-",
                        f"{st.median([r['latency_s'] for r in rs]):.0f}" if rs else "-"]
            rows.append(row)
    header = ["task", "model"]
    for v in variants:
        header += [f"{LONG[v]} success", f"{LONG[v]} per-trial %", f"{LONG[v]} tokens/success", f"{LONG[v]} latency med"]
    out += ["## 3. Per task", "", table(header, rows), ""]

    # 4. Per instance
    rows = []
    for inst in sorted({r["instance"] for r in runs}):
        for m, name in MODELS.items():
            row = [inst, name]
            for v in variants:
                rs = [r for r in runs if r["instance"] == inst and r["model"] == m and r["harness_variant"] == v]
                ok = sum(r["_ok"] for r in rs)
                scores = [r["score"] for r in rs if isinstance(r.get("score"), (int, float))]
                row += [f"{ok}/{len(rs)}", mean_sd([r["total_tokens"] for r in rs]), mean_sd(scores, "{:.2f}"),
                        sum(r["cutoff_replies"] for r in rs)]
            rows.append(row)
    header = ["instance", "model"]
    for v in variants:
        s = SHORT[v]
        header += [f"{s} ok", f"{s} tokens/run", f"{s} score", f"{s} cut-offs"]
    out += ["## 4. Per instance", "", "Tokens: per run, mean ± std. Score: the verifier's score of the run's last attempt, when it has one.", "",
            table(header, rows), ""]

    # 5. Failure classes and cut-offs
    rows = []
    for m, name in MODELS.items():
        for v in variants:
            rs = [r for r in runs if r["model"] == m and r["harness_variant"] == v]
            failed = [r for r in rs if not r["_ok"]]
            classes = Counter(run_class(by_run[r["run_id"]]) if by_run[r["run_id"]] else "c" for r in failed)
            att = [a for r in rs for a in by_run[r["run_id"]]]
            rows.append([name, v, len(failed), classes["a"], classes["d"], classes["b"], classes["c"],
                         sum(r["_timeout"] for r in rs), sum(r["cutoff_replies"] for r in rs),
                         f"{sum(r['cutoff_reply_total_tokens'] for r in rs):,}", sum(r.get("recoveries", 0) for r in rs),
                         f"{st.mean([len(by_run[r['run_id']]) for r in rs]):.2f}",
                         sum(1 for a in att if not a.get("arguments_match_expected"))])
    out += ["## 5. Failures, cut-offs and recoveries", "",
            "(a) cut off without a tool call; (d) cut off inside the submit-only last step; (b) reached the last step and ended without submitting; (c) other "
            "(verifier invalid, outer agent changed inputs, run timeout, ...). Timeouts: the app's 180 s run limit (also in (c)).", "",
            table(["model", "harness", "failed runs", "(a)", "(d)", "(b)", "(c)", "of which timeouts", "cut-off replies",
                   "tokens in cut-off replies", "recoveries", "attempts / run", "attempts with changed inputs"], rows), ""]

    # 6. The submit-only last step: what forced submissions did
    base_ok = {(r["instance"], r["model"], r["trial"]): r["_ok"] for r in runs if r["harness_variant"] == "baseline"}
    rows = []
    for v in [v for v in others if v in SUBMIT_STEP]:
        for m, name in MODELS.items():
            rs = [r for r in runs if r["model"] == m and r["harness_variant"] == v]
            att = [a for r in rs for a in by_run[r["run_id"]]]
            final = [a for a in att if a.get("reached_final_submit_step")]
            forced = [a for a in final if a.get("submitted_at_final_step")]
            ended = [a for a in forced if not a.get("valid") and a.get("later_attempts_in_run") == 0]
            empty = 0
            for a in forced:
                sub = [c for c in calls if c["run_id"] == a["run_id"] and c.get("attempt_index") == a["attempt_index"] and c.get("final_submit_step")]
                args_text = sub[-1]["tool_calls"][0]["arguments"] if sub and sub[-1].get("tool_calls") else ""
                try:
                    if not any(json.loads(args_text).values()):
                        empty += 1
                except (ValueError, AttributeError):
                    pass
            harmed = [a for a in ended if base_ok.get((a["instance"], a["model"], a["trial"]))]
            rows.append(([name, v] if multi else [name]) + [len(final), len(forced), sum(1 for a in forced if a.get("valid")), empty,
                                                            len(ended), len(harmed),
                                                            sum(1 for a in final if a.get("failure_reason") == "cut_off_in_final_submit")])
    out += ["## 6. Submit-only last step" + (" (submit-only and cap-aware)" if multi else " (cap-aware)"), "",
            "Ended the run: the forced submission was invalid and the outer agent did not call the task again. "
            "Baseline passed: of those, the ones whose baseline run of the same instance and trial passed (candidate harm).", "",
            table((["model", "harness"] if multi else ["model"]) + ["attempts reaching it", "submitted there", "valid", "empty submission",
                                                                   "invalid, ended the run", "... and baseline passed", "(d) cut off there"], rows), ""]

    # 7. Infrastructure failures
    rows = []
    for m, name in MODELS.items():
        for v in variants:
            rs = [r for r in runs_all if r["model"] == m and r["harness_variant"] == v]
            reqs = sum(r["inner_requests"] + r["outer_requests"] for r in rs)
            http = sum(r.get("http_attempts", 0) for r in rs)
            rows.append([name, v, len(rs), sum(r.get("infra_affected", False) for r in rs),
                         f"{sum(r.get('requests_failed_infra', 0) for r in rs)}/{reqs}",
                         f"{sum(r.get('http_attempts_failed_infra', 0) for r in rs)}/{http}",
                         sorted({p for r in rs for p in r.get("providers", [])})])
    skipped = [e for e in pins if e.get("event") == "cell_skipped"]
    switches = [e for e in pins if e.get("event") in ("switch", "stop")]
    out += ["## 7. Infrastructure failures (PIN_RULE)", "",
            "Runs logged including infrastructure failures (not counted above). Per request: model requests that failed for good on the provider side / all; "
            "HTTP attempts (with the backend's retries) that failed on the provider side / all.", "",
            table(["model", "harness", "runs logged", "infrastructure failures", "requests failed", "HTTP attempts failed", "served by"], rows), "",
            f"Cells skipped after 3 infrastructure failures: {len(skipped)} {[e['cell'] for e in skipped]}. Provider switches/stops: {switches or 'none'}.", ""]

    # 8. Differences with 95% bootstrap confidence intervals
    for i, v in enumerate(others):
        if i == 0:
            out += [f"## 8. Differences {'each variant' if multi else LONG[v]} minus baseline, with 95% bootstrap confidence intervals", "",
                    f"Paired units: (instance, trial) with both a counted baseline and a counted {'variant' if multi else LONG[v]} run. Stratified bootstrap: within each instance "
                    f"its trials are resampled with replacement (baseline and {'variant' if multi else LONG[v]} run of a trial stay together), {BOOT} resamples, seed {SEED}, "
                    "percentile intervals. This interval is conditional on the fixed set of instances (it covers trial-to-trial noise, not the choice of instances). "
                    "The row 'instances resampled' instead resamples whole instances (each with all its trials), a wider interval that also covers instance choice; "
                    "it is given at the model level only, since a task has 4 to 6 instances. Latency is the whole run in seconds. "
                    "'per success' = sum over the units / successes in the units.", ""]
            if multi:
                out += ["Per-task rows are for reference only: with this many intervals some will exclude 0 by chance.", ""]
        if multi:
            out += [f"### {LONG[v]} minus baseline", ""]
        rows = []
        for m, name in MODELS.items():
            units = paired_units(runs, m, "baseline", v)
            rows.append(diff_row(name, "all tasks", units, by_instance=False))
            rows.append(diff_row(name, "all tasks (instances resampled)", units, by_instance=True))
            for t in tasks:
                rows.append(diff_row(name, t, [u for u in units if u[0]["task"] == t], by_instance=False))
        out += [table(["model", "scope", "pairs", "success (pp)", "tokens / run", "tokens / success", "tokens / success (%)",
                       "latency / run (s)", "latency / success (s)"], rows), ""]

    # 9. Where the token and time savings come from: successful vs failed runs
    out += ["## 9. Successful and failed runs separately", "",
            "Mean tokens and latency of successful runs and of failed runs, and attempts per run, per model and harness. "
            "'Ended by forced submit': failed runs whose last attempt submitted invalidly at the submit-only last step and that the outer agent did not "
            "call again. Their paired baseline runs (same instance and trial) are described in the last two columns: how many failed too, and their mean attempts.", ""]
    rows = []
    for m, name in MODELS.items():
        base = {(r["instance"], r["trial"]): r for r in runs if r["model"] == m and r["harness_variant"] == "baseline"}
        for v in variants:
            rs = [r for r in runs if r["model"] == m and r["harness_variant"] == v]
            okr = [r for r in rs if r["_ok"]]
            fail = [r for r in rs if not r["_ok"]]
            forced = [r for r in fail if ended_by_forced_submit(by_run[r["run_id"]])]
            paired = [base[(r["instance"], r["trial"])] for r in forced if (r["instance"], r["trial"]) in base]
            rows.append([name, v, f"{len(okr)} / {len(fail)}",
                         f"{st.mean([r['total_tokens'] for r in okr]):,.0f}" if okr else "-",
                         f"{st.mean([r['total_tokens'] for r in fail]):,.0f}" if fail else "-",
                         f"{st.mean([r['latency_s'] for r in okr]):.0f}" if okr else "-",
                         f"{st.mean([r['latency_s'] for r in fail]):.0f}" if fail else "-",
                         f"{st.mean([r['_attempts'] for r in okr]):.2f}" if okr else "-",
                         f"{st.mean([r['_attempts'] for r in fail]):.2f}" if fail else "-",
                         f"{sum(r['total_tokens'] for r in fail):,}",
                         f"{len(forced)} ({st.mean([r['total_tokens'] for r in forced]):,.0f})" if forced else ("0" if v in SUBMIT_STEP else "-"),
                         f"{sum(not p['_ok'] for p in paired)}/{len(paired)}" if paired else "-",
                         f"{st.mean([p['_attempts'] for p in paired]):.2f}" if paired else "-"])
    out += [table(["model", "harness", "runs ok / failed", "tokens / successful run", "tokens / failed run", "latency / successful run (s)",
                   "latency / failed run (s)", "attempts / successful run", "attempts / failed run", "tokens in failed runs (sum)",
                   "ended by forced submit (mean tokens)", "... paired baseline failed too", "... paired baseline attempts / run"], rows), ""]
    out += ["Decomposition of the change in mean tokens per run: (sum over successful runs + sum over failed runs) / runs, "
            "split into the part from successful runs and the part from failed runs (they add up to the difference in tokens / run). "
            "Failed-run mean difference: mean tokens of failed runs, variant minus baseline, with a 95% interval from the same stratified bootstrap "
            "(resampling paired trials within instances).", ""]
    rows = []
    for v in others:
        for m, name in MODELS.items():
            units = paired_units(runs, m, "baseline", v)
            n = len(units)

            def parts(us):
                d_ok = (sum(u[1]["total_tokens"] for u in us if u[1]["_ok"]) - sum(u[0]["total_tokens"] for u in us if u[0]["_ok"])) / len(us)
                d_fail = (sum(u[1]["total_tokens"] for u in us if not u[1]["_ok"]) - sum(u[0]["total_tokens"] for u in us if not u[0]["_ok"])) / len(us)
                f0 = [u[0]["total_tokens"] for u in us if not u[0]["_ok"]]
                f1 = [u[1]["total_tokens"] for u in us if not u[1]["_ok"]]
                a0 = [u[0]["_attempts"] for u in us]
                a1 = [u[1]["_attempts"] for u in us]
                return [d_ok + d_fail, d_ok, d_fail, (st.mean(f1) - st.mean(f0)) if f0 and f1 else math.nan, st.mean(a1) - st.mean(a0)]

            point = parts(units)
            cis = bootstrap(units, False, stat=parts)
            rows.append(([name, v] if multi else [name]) + [n] + ci_cells(point, cis, ["{:+,.0f}", "{:+,.0f}", "{:+,.0f}", "{:+,.0f}", "{:+.2f}"]))
    out += [table((["model", "harness"] if multi else ["model"]) + ["pairs", "tokens / run", "... from successful runs", "... from failed runs",
                                                                   "tokens / failed run", "attempts / run"], rows), ""]

    if multi and set(ORDER) <= set(variants):
        # 10. 2x2: each flag alone, both, interaction
        out += ["## 10. 2 x 2 factorial (this tag's runs only)", "",
                "Units: (instance, trial) with a counted run of all four variants. Recover alone = recover-only minus baseline; submit alone = submit-only minus baseline; "
                "both = cap-aware minus baseline; interaction = (cap-aware minus submit-only) minus (recover-only minus baseline), i.e. how much the effect of "
                "recovery changes when the submit-only step is also on (0 = the two effects add up). 95% intervals: same stratified bootstrap. "
                "The single-effect rows repeat section 8 restricted to complete units.", ""]
        rows = []
        for m, name in MODELS.items():
            units = units_of(runs, m, ORDER)
            cells = [arm([u[k] for u in units]) for k in range(4)]
            for k, v in enumerate(ORDER):
                c = cells[k]
                rows.append([name, f"cell: {LONG[v]}", len(units), f"{c[0]:.1f}%", f"{c[1]:,.0f}", f"{c[2]:,.0f}", "", f"{c[3]:.1f}", f"{c[4]:.1f}"])
            for label, idx in (("recover alone", (0, 1)), ("submit alone", (0, 2)), ("both", (0, 3))):
                pair_units = [(u[idx[0]], u[idx[1]]) for u in units]
                rows.append(diff_row(name, label, pair_units, by_instance=False))
                rows.append(diff_row(name, f"{label} (instances resampled)", pair_units, by_instance=True))
            point = interaction_stats(units)
            cis = bootstrap(units, False, stat=interaction_stats)
            fm = ["{:+.1f}", "{:+,.0f}", "{:+,.0f}", "{:+.1f}", "{:+.1f}"]
            c = ci_cells(point, cis, fm)
            rows.append([name, "interaction", len(units), c[0], c[1], c[2], "", c[3], c[4]])
        out += [table(["model", "row", "units", "success (pp or %)", "tokens / run", "tokens / success", "tokens / success (%)",
                       "latency / run (s)", "latency / success (s)"], rows), ""]

        # 11. Consistency of this tag's baseline with the main experiment's baseline
        _, main_runs, _, _, _ = prepare("main")
        rows = []
        for v in ("baseline", "cap_aware"):
            for m, name in MODELS.items():
                a = [r for r in main_runs if r["model"] == m and r["harness_variant"] == v]
                b = [r for r in runs if r["model"] == m and r["harness_variant"] == v]
                if not a or not b:
                    continue
                a3 = [r for r in a if r["trial"] <= max(trials)]
                ok_a, ok_b = sum(r["_ok"] for r in a), sum(r["_ok"] for r in b)
                p = fisher_exact(ok_a, len(a) - ok_a, ok_b, len(b) - ok_b)

                def unpaired(us):
                    xa = [r for r in us if r["_src"] == "a"]
                    xb = [r for r in us if r["_src"] == "b"]
                    sa, sb = arm(xa), arm(xb)
                    return [sb[0] - sa[0], sb[1] - sa[1], sb[3] - sa[3]]

                pool = [dict(r, _src="a") for r in a] + [dict(r, _src="b") for r in b]
                # Stratified by (instance, source): resample each instance's runs within each experiment.
                rng = random.Random(SEED)
                groups: dict[tuple, list] = defaultdict(list)
                for r in pool:
                    groups[(r["instance"], r["_src"])].append(r)
                keys = sorted(groups)
                samples = [unpaired([r for k in keys for r in rng.choices(groups[k], k=len(groups[k]))]) for _ in range(BOOT)]
                cis = []
                for j in range(3):
                    vals = sorted(s[j] for s in samples)
                    cis.append((vals[int(0.025 * BOOT)], vals[int(0.975 * BOOT) - 1]))
                c = ci_cells(unpaired(pool), cis, ["{:+.1f}", "{:+,.0f}", "{:+.1f}"])
                rows.append([name, v, pct(ok_a, len(a)), f"{100 * st.mean([r['_ok'] for r in a3]):.1f}% (trials {min(trials)}-{max(trials)})",
                             pct(ok_b, len(b)), c[0], f"{p:.3f}", c[1], c[2]])
        out += ["## 11. Consistency with the main experiment (not pooled)", "",
                "The same variant in the main experiment (5 trials, earlier) and in this tag (run later). Differences are this tag minus main, "
                "with 95% intervals from a bootstrap that resamples each instance's runs within each experiment. Fisher: two-sided exact test on pass/fail counts.", "",
                table(["model", "harness", "main success", "main, same trial numbers", f"{args.tag} success", "success difference (pp)",
                       "Fisher p", "tokens / run difference", "latency / run difference (s)"], rows), ""]

    # 12. Pairs that changed outcome, by the cause of the variant's failure
    def loss_cause(r: dict) -> str:
        att = by_run[r["run_id"]]
        if ended_by_forced_submit(att):
            return "invalid forced submit"
        if r["_timeout"]:
            return "timeout"
        c = run_class(att)
        if c == "c":
            return "recovered, then invalid" if any(a.get("recoveries") for a in att) else "invalid or other"
        return f"class ({c})"

    causes = ["invalid forced submit", "recovered, then invalid", "invalid or other", "timeout", "class (a)", "class (b)", "class (d)"]
    rows = []
    for v in others:
        for m, name in MODELS.items():
            pairs = paired_units(runs, m, "baseline", v)
            lost = Counter(loss_cause(u[1]) for u in pairs if u[0]["_ok"] and not u[1]["_ok"])
            won = Counter(f"class ({run_class(by_run[u[0]['run_id']])})" for u in pairs if u[1]["_ok"] and not u[0]["_ok"])
            rows.append([name, v, sum(lost.values())] + [lost.get(c, 0) for c in causes] +
                        [sum(won.values()), ", ".join(f"{k} {n}" for k, n in sorted(won.items())) or "-"])
    out += ["## 12. Pairs that changed outcome, by cause", "",
            "Lost: the baseline run of an (instance, trial) passed and the variant's run failed, split by why the variant's run failed "
            "(invalid forced submit: ended on an invalid submission at the submit-only last step with no later attempt; recovered, then invalid: "
            "class (c) with at least one truncation recovery; the classes as in section 5). Won: the reverse, split by the baseline run's failure class.", "",
            table(["model", "harness", "lost"] + causes + ["won", "won: baseline failure class"], rows), ""]

    path = ROOT / "analysis" / "tables" / f"{args.tag}.results.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out))
    print("\n".join(out))
    print(f"\nwrote {path}")

    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed: figures skipped (tables written)")
        return
    fig, axes = plt.subplots(2, len(MODELS), figsize=((6 if not multi else 8) * len(MODELS), 7), squeeze=False)
    width = 0.38 if len(variants) == 2 else 0.8 / len(variants)
    for col, (m, name) in enumerate(MODELS.items()):
        for row, metric in enumerate(("success", "tokens")):
            ax = axes[row][col]
            for k, v in enumerate(variants):
                means, errs = [], []
                for t in tasks:
                    rs = [r for r in runs if r["task"] == t and r["model"] == m and r["harness_variant"] == v]
                    if metric == "success":
                        per_trial = [100 * st.mean([r["_ok"] for r in rs if r["trial"] == tr]) for tr in trials if any(r["trial"] == tr for r in rs)]
                        means.append(st.mean(per_trial) if per_trial else 0)
                        errs.append(st.stdev(per_trial) if len(per_trial) > 1 else 0)
                    else:
                        per_trial = []
                        for tr in trials:
                            rt = [r for r in rs if r["trial"] == tr]
                            ok = sum(r["_ok"] for r in rt)
                            if ok:
                                per_trial.append(sum(r["total_tokens"] for r in rt) / ok / 1000)
                        means.append(st.mean(per_trial) if per_trial else 0)
                        errs.append(st.stdev(per_trial) if len(per_trial) > 1 else 0)
                xs = [i + (k - (len(variants) - 1) / 2) * width for i in range(len(tasks))]
                ax.bar(xs, means, width * 0.92, yerr=errs, capsize=2, label=LABELS.get(v, v), color=COLORS.get(v),
                       error_kw={"elinewidth": 1, "ecolor": "#555555"}, zorder=2)
            ax.set_xticks(range(len(tasks)))
            ax.set_xticklabels(tasks, rotation=20, ha="right", fontsize=8)
            ax.set_ylabel("success rate (%)" if metric == "success" else "total tokens per success (thousands)")
            ax.set_title(f"{name}: {'success rate' if metric == 'success' else 'tokens per success'} (mean ± std over trials)", fontsize=9)
            if metric == "success":
                ax.set_ylim(0, 105)
            ax.grid(axis="y", color="#e5e5e5", linewidth=0.8, zorder=0)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=len(labels), frameon=False, fontsize=9)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig_path = ROOT / "analysis" / "figs" / f"{args.tag}_success_tokens.png"
    fig_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(fig_path, dpi=150)
    print(f"wrote {fig_path}")


if __name__ == "__main__":
    main()
