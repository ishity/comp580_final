"""Turn logs/raw/ into the JSONL files every table and figure is made from (logs/jsonl/).

This is the only analysis step that reads logs/raw/ (events, workspace snapshots, ledgers). Its
output, logs/jsonl/<tag>.*.jsonl, is what git keeps; analysis/task0_summary.py and
analysis/make_plots.py read nothing else. logs/raw/ itself is archived as a tar.gz and not
committed.

    harness/nanoagent/.venv/bin/python analysis/derive.py --tag task0

writes, under logs/jsonl/:
  <tag>.runs.jsonl                                            copied from logs/raw/; a run whose recorded
                           calls include a provider-side failure under the current INFRA_MARKERS
                           (scripts/run_matrix.py) that the markers missed at run time is marked an
                           infrastructure failure here (infra_reclassified), as --resume treats it
  <tag>.attempts.jsonl, <tag>.calls.jsonl                     copied unchanged from logs/raw/
  <tag>.pins.jsonl                                            copied, when the run pinned providers
  <tag>.ledgers.jsonl      one line per run: the run-end ledger of the instance's own arguments
                           (which file, whether one matched) and how much of each budget it spent
  <tag>.counterfactual.jsonl  what each unsubmitted attempt could have submitted, scored by the
                           plugin's own verifier (analysis/counterfactual_submit.py)
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "logs" / "raw"
OUT = ROOT / "logs" / "jsonl"


def _number_or_same(x, y) -> bool:
    # Ledgers store decimals as numbers, the task input as strings ("0.80"): compare as numbers.
    if isinstance(x, (int, float, str)) and str(x).replace(".", "", 1).isdigit():
        try:
            return float(x) == float(y)
        except (TypeError, ValueError):
            return False
    return x == y


def ledger_summary(run: dict, attempts: list[dict]) -> dict:
    """The run-end ledger for the instance's own arguments and the budget it spent."""
    base = {"run_id": run["run_id"], "task": run["task"], "instance": run["instance"]}
    folder = RAW / "workspaces" / run["run_id"] / "ledgers"
    files = sorted(folder.glob("*.json")) if folder.exists() else []
    args = next((a["arguments"] for a in attempts if a.get("arguments_match_expected")), None)
    if args is None:
        return {**base, "matched": False, "why": "no attempt with the instance's arguments", "files": [f.name for f in files]}
    match = None
    for f in files:
        ledger = json.loads(f.read_text())
        if all(_number_or_same(ledger[k], v) for k, v in args.items() if k in ledger):
            match = (f.name, ledger)
            break
    name, ledger = match if match else (None, None)
    out = {**base, "matched": ledger is not None, "file": name, "files": [f.name for f in files]}
    task = run["task"]
    if task == "find-similar-pairs":
        out.update(budget=args["budget"], used=0 if ledger is None else sum(len(c["scored"]) for c in ledger["calls"]),
                   qualifying=0 if ledger is None else len({(i["a"], i["b"]) for c in ledger["calls"] for i in c.get("qualifying", [])}))
    elif task == "find-frequent-pairs":
        out.update(memory_budget=args["memory_budget"], query_budget=args["query_budget"],
                   memory_used=0 if ledger is None else sum(s["charged"] for s in ledger["sketches"]),
                   queries_used=0 if ledger is None else sum(len(c["counted"]) for c in ledger["counts"]),
                   qualifying=0 if ledger is None else len({(i["a"], i["b"]) for c in ledger["counts"] for i in c.get("qualifying", [])}))
    elif task == "find-concept-gaps":
        out.update(cost_budget=args["cost_budget"],
                   used=0 if ledger is None else sum(c["charged"] for c in ledger["signatures"]) + sum(c["charged"] for c in ledger["checks"]),
                   qualifying=0 if ledger is None else len({(i["a"], i["b"]) for c in ledger["checks"] for i in c.get("gaps", [])}))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--tag", default="task0")
    parser.add_argument("--skip-counterfactual", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    runs = [json.loads(line) for line in open(RAW / f"{args.tag}.runs.jsonl")]
    ids = {r["run_id"] for r in runs}
    pins = RAW / f"{args.tag}.pins.jsonl"
    if pins.exists():
        shutil.copyfile(pins, OUT / pins.name)
    sys.path.insert(0, str(ROOT / "scripts"))
    from run_matrix import call_infra  # the runner's own PIN_RULE classifier

    failed_infra: dict[str, int] = {}
    for line in open(RAW / f"{args.tag}.calls.jsonl"):
        call = json.loads(line)
        if call.get("run_id") in ids and call_infra(call):
            failed_infra[call["run_id"]] = failed_infra.get(call["run_id"], 0) + 1
    with open(OUT / f"{args.tag}.runs.jsonl", "w") as dst:
        for line in open(RAW / f"{args.tag}.runs.jsonl"):
            run = json.loads(line)
            if run["run_id"] in failed_infra and not run.get("infra_affected"):
                run.update(infra_affected=True, counted_in_results=False, requests_failed_infra=failed_infra[run["run_id"]],
                           infra_reclassified="a call failed on the provider side under INFRA_MARKERS added after the run")
                print(f"reclassified as infrastructure failure: {run['run_id']} {run['instance']} {run['model']} t{run['trial']} {run['harness_variant']}")
                line = json.dumps(run) + "\n"
            dst.write(line)
    # A run killed midway (before its run line, which is written last) may have left attempt and
    # call lines; it is run again on --resume, so those orphan lines are left out here.
    dropped = {}
    for kind in ("attempts", "calls"):
        dropped[kind] = 0
        with open(RAW / f"{args.tag}.{kind}.jsonl") as src, open(OUT / f"{args.tag}.{kind}.jsonl", "w") as dst:
            for line in src:
                if json.loads(line).get("run_id") in ids:
                    dst.write(line)
                else:
                    dropped[kind] += 1
    if any(dropped.values()):
        print(f"left out lines of runs without a run line: {dropped}")
    attempts = [json.loads(line) for line in open(OUT / f"{args.tag}.attempts.jsonl")]
    by_run: dict[str, list[dict]] = {}
    for a in attempts:
        by_run.setdefault(a["run_id"], []).append(a)
    with open(OUT / f"{args.tag}.ledgers.jsonl", "w") as out:
        for run in runs:
            out.write(json.dumps(ledger_summary(run, by_run.get(run["run_id"], []))) + "\n")
    if not args.skip_counterfactual:
        subprocess.run([sys.executable, str(ROOT / "analysis" / "counterfactual_submit.py"), "--tag", args.tag], check=True)
    print(f"wrote {OUT}/{args.tag}.*.jsonl")


if __name__ == "__main__":
    main()
