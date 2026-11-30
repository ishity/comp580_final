"""Every table and figure of the main experiment, from logs/jsonl/ only (see analysis/derive.py).

    harness/nanoagent/.venv/bin/python analysis/derive.py --tag main --skip-counterfactual
    python3 analysis/make_plots.py --tag main                     # tables only, any Python 3
    .venv-analysis/bin/python analysis/make_plots.py --tag main  # tables and the figure (NOTES.md)

writes analysis/tables/<tag>.results.md (all tables) and, when matplotlib is importable,
analysis/figs/<tag>_success_tokens.png (the main plot: success rate and total tokens per success,
per task and model, baseline vs cap-aware). The tables need only the standard library.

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
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JSONL = ROOT / "logs" / "jsonl"
MODELS = {"deepseek/deepseek-v4-flash-0731": "DeepSeek V4 Flash", "openai/gpt-oss-120b": "gpt-oss-120b"}
VARIANTS = ["baseline", "cap_aware"]
# Fixed per variant (never by order): categorical slots 1-4 of the dataviz default palette.
COLORS = {"baseline": "#257de0", "cap_aware": "#f47230", "recover_only": "#00b894", "submit_only": "#f2a600"}
LABELS = {"baseline": "baseline", "cap_aware": "cap-aware (both flags)", "recover_only": "recover only", "submit_only": "submit only"}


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


BOOT = 10000
SEED = 580


def paired_units(runs: list[dict], model: str, a: str = "baseline", b: str = "cap_aware") -> list[tuple[dict, dict]]:
    pairs: dict[tuple, dict] = defaultdict(dict)
    for r in runs:
        if r["model"] == model:
            pairs[(r["instance"], r["trial"])][r["harness_variant"]] = r
    return [(p[a], p[b]) for _, p in sorted(pairs.items()) if a in p and b in p]


def unit_stats(units: list[tuple[dict, dict]]) -> list[float]:
    """cap minus base: success pp, tokens/run, tokens/success, tokens/success %, latency/run, latency/success."""
    out = []
    agg = []
    for k in (0, 1):
        rs = [u[k] for u in units]
        ok = sum(r["_ok"] for r in rs)
        tok = sum(r["total_tokens"] for r in rs)
        lat = sum(r["latency_s"] for r in rs)
        agg.append((100 * ok / len(rs), tok / len(rs), tok / ok if ok else math.nan, lat / len(rs), lat / ok if ok else math.nan))
    (s0, t0, ts0, l0, ls0), (s1, t1, ts1, l1, ls1) = agg
    out = [s1 - s0, t1 - t0, ts1 - ts0, 100 * (ts1 / ts0 - 1), l1 - l0, ls1 - ls0]
    return out


def bootstrap(units: list[tuple[dict, dict]], by_instance: bool) -> list[tuple[float, float]]:
    import random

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
        samples.append(unit_stats(sample))
    cis = []
    for j in range(len(samples[0])):
        vals = sorted(v[j] for v in samples if not math.isnan(v[j]))
        if len(vals) < 0.95 * BOOT:  # a resample without successes in one arm: ratio undefined too often
            cis.append((math.nan, math.nan))
        else:
            cis.append((vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]))
    return cis


def diff_row(name: str, scope: str, units: list[tuple[dict, dict]], by_instance: bool) -> list:
    if not units:
        return [name, scope, 0] + ["-"] * 6
    point = unit_stats(units)
    cis = bootstrap(units, by_instance)
    fmts = ["{:+.1f}", "{:+,.0f}", "{:+,.0f}", "{:+.0f}%", "{:+.1f}", "{:+.1f}"]
    cells = []
    for p, (lo, hi), f in zip(point, cis, fmts):
        if math.isnan(p):
            cells.append("-")
        elif math.isnan(lo):
            cells.append(f"{f.format(p)} [n/a]")
        else:
            cells.append(f"{f.format(p)} [{f.format(lo)}, {f.format(hi)}]")
    return [name, scope, len(units)] + cells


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--tag", default="main")
    args = parser.parse_args()
    runs_all = load(JSONL / f"{args.tag}.runs.jsonl")
    attempts = load(JSONL / f"{args.tag}.attempts.jsonl")
    calls = load(JSONL / f"{args.tag}.calls.jsonl")
    pins = load(JSONL / f"{args.tag}.pins.jsonl")
    by_run: dict[str, list[dict]] = defaultdict(list)
    for a in attempts:
        by_run[a["run_id"]].append(a)
    for r in runs_all:
        r["_ok"] = any(a.get("valid") and a.get("arguments_match_expected") for a in by_run[r["run_id"]])
        r["_timeout"] = "timed out" in f"{r.get('failure_reason')}{r.get('terminal_error')}"
    runs = [r for r in runs_all if r.get("counted_in_results", True)]
    trials = sorted({r["trial"] for r in runs})
    out: list[str] = [f"# Main experiment results ({args.tag})", "",
                      f"{len(runs_all)} runs logged, {len(runs)} counted, trials {trials}. Generated by analysis/make_plots.py from logs/jsonl/ only.", ""]

    # 1. Primary metrics per model x variant
    rows = []
    for m, name in MODELS.items():
        for v in VARIANTS:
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
            lat_ok = [r["latency_s"] for r in rs if r["_ok"]]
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
    rows = []
    for m, name in MODELS.items():
        pairs = defaultdict(dict)
        for r in runs:
            if r["model"] == m:
                pairs[(r["instance"], r["trial"])][r["harness_variant"]] = r["_ok"]
        both = [p for p in pairs.values() if len(p) == 2]
        b = sum(1 for p in both if p["baseline"] and not p["cap_aware"])
        c = sum(1 for p in both if p["cap_aware"] and not p["baseline"])
        rows.append([name, len(both), sum(1 for p in both if p["baseline"] and p["cap_aware"]), b, c,
                     sum(1 for p in both if not p["baseline"] and not p["cap_aware"]), f"{mcnemar_exact(b, c):.3f}"])
    out += ["## 2. Paired outcomes (same instance, model and trial)", "",
            table(["model", "pairs", "both pass", "baseline only", "cap-aware only", "neither", "exact McNemar p"], rows), ""]

    # 3. Per task
    tasks = sorted({r["task"] for r in runs})
    rows = []
    for t in tasks:
        for m, name in MODELS.items():
            row = [t, name]
            for v in VARIANTS:
                rs = [r for r in runs if r["task"] == t and r["model"] == m and r["harness_variant"] == v]
                ok = sum(r["_ok"] for r in rs)
                per_trial = [100 * st.mean([r["_ok"] for r in rs if r["trial"] == tr]) for tr in trials if any(r["trial"] == tr for r in rs)]
                row += [pct(ok, len(rs)), mean_sd(per_trial, "{:.0f}"),
                        f"{sum(r['total_tokens'] for r in rs) // max(1, ok):,}" if ok else "-",
                        f"{st.median([r['latency_s'] for r in rs]):.0f}" if rs else "-"]
            rows.append(row)
    out += ["## 3. Per task", "",
            table(["task", "model", "baseline success", "baseline per-trial %", "baseline tokens/success", "baseline latency med",
                   "cap-aware success", "cap-aware per-trial %", "cap-aware tokens/success", "cap-aware latency med"], rows), ""]

    # 4. Per instance
    rows = []
    for inst in sorted({r["instance"] for r in runs}):
        for m, name in MODELS.items():
            row = [inst, name]
            for v in VARIANTS:
                rs = [r for r in runs if r["instance"] == inst and r["model"] == m and r["harness_variant"] == v]
                ok = sum(r["_ok"] for r in rs)
                scores = [r["score"] for r in rs if isinstance(r.get("score"), (int, float))]
                row += [f"{ok}/{len(rs)}", mean_sd([r["total_tokens"] for r in rs]), mean_sd(scores, "{:.2f}"),
                        sum(r["cutoff_replies"] for r in rs)]
            rows.append(row)
    out += ["## 4. Per instance", "", "Tokens: per run, mean ± std. Score: the verifier's score of the run's last attempt, when it has one.", "",
            table(["instance", "model", "base ok", "base tokens/run", "base score", "base cut-offs",
                   "cap ok", "cap tokens/run", "cap score", "cap cut-offs"], rows), ""]

    # 5. Failure classes and cut-offs
    rows = []
    for m, name in MODELS.items():
        for v in VARIANTS:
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
    for m, name in MODELS.items():
        rs = [r for r in runs if r["model"] == m and r["harness_variant"] == "cap_aware"]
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
        rows.append([name, len(final), len(forced), sum(1 for a in forced if a.get("valid")), empty, len(ended), len(harmed),
                     sum(1 for a in final if a.get("failure_reason") == "cut_off_in_final_submit")])
    out += ["## 6. Submit-only last step (cap-aware)", "",
            "Ended the run: the forced submission was invalid and the outer agent did not call the task again. "
            "Baseline passed: of those, the ones whose baseline run of the same instance and trial passed (candidate harm).", "",
            table(["model", "attempts reaching it", "submitted there", "valid", "empty submission", "invalid, ended the run",
                   "... and baseline passed", "(d) cut off there"], rows), ""]

    # 7. Infrastructure failures
    rows = []
    for m, name in MODELS.items():
        for v in VARIANTS:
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
    out += ["## 8. Differences cap-aware minus baseline, with 95% bootstrap confidence intervals", "",
            f"Paired units: (instance, trial) with both a counted baseline and a counted cap-aware run. Stratified bootstrap: within each instance "
            f"its trials are resampled with replacement (baseline and cap-aware run of a trial stay together), {BOOT} resamples, seed {SEED}, "
            "percentile intervals. This interval is conditional on the fixed set of instances (it covers trial-to-trial noise, not the choice of instances). "
            "The row 'instances resampled' instead resamples whole instances (each with all its trials), a wider interval that also covers instance choice; "
            "it is given at the model level only, since a task has 4 to 6 instances. Latency is the whole run in seconds. "
            "'per success' = sum over the units / successes in the units.", ""]
    rows = []
    for m, name in MODELS.items():
        units = paired_units(runs, m)
        rows.append(diff_row(name, "all tasks", units, by_instance=False))
        rows.append(diff_row(name, "all tasks (instances resampled)", units, by_instance=True))
        for t in tasks:
            rows.append(diff_row(name, t, [u for u in units if u[0]["task"] == t], by_instance=False))
    out += [table(["model", "scope", "pairs", "success (pp)", "tokens / run", "tokens / success", "tokens / success (%)",
                   "latency / run (s)", "latency / success (s)"], rows), ""]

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
    fig, axes = plt.subplots(2, len(MODELS), figsize=(6 * len(MODELS), 7), squeeze=False)
    width = 0.38
    for col, (m, name) in enumerate(MODELS.items()):
        for row, metric in enumerate(("success", "tokens")):
            ax = axes[row][col]
            for k, v in enumerate(VARIANTS):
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
                xs = [i + (k - 0.5) * width for i in range(len(tasks))]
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
