"""What an unsubmitted attempt could have submitted, scored by the plugin's own verifier.

For every inner attempt that ended without a submission, take the workspace as the attempt left
it (logs/raw/workspaces/<run_id>/attempt<k>/, recorded from trial 2 on; for trial 1 only the
run's final workspace was kept, so only the run's last attempt is estimated) and build the
submission the task's instructions prescribe: every item a tool returned as qualifying, which the
plugin's ledger records. Score it with NanoAgent's verify_task (the plugin's unmodified verifier)
against the task's reference, pinned in an empty scratch workspace as run_task does.

Only the three yi10 budget plugins (find-similar-pairs, find-frequent-pairs, find-concept-gaps)
keep such a ledger; other tasks are reported as not estimable. Nothing here calls a model.

    harness/nanoagent/.venv/bin/python analysis/counterfactual_submit.py [--tag task0]
writes logs/jsonl/<tag>.counterfactual.jsonl, one line per unsubmitted attempt (run by analysis/derive.py).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "logs" / "raw"
INSTALLS = ROOT / ".state" / "nanoagent-installs"

# The ledger list and the field holding each call's qualifying items, per task.
QUALIFYING = {
    "find-similar-pairs": ("calls", "qualifying"),
    "find-frequent-pairs": ("counts", "qualifying"),
    "find-concept-gaps": ("checks", "gaps"),
}


def _runner():
    spec = importlib.util.spec_from_file_location("run_matrix", ROOT / "scripts" / "run_matrix.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def submission(snapshot: Path, task: str) -> dict | None:
    """Every qualifying item any ledger in the snapshot records, each once, as the task's output."""
    listing, field = QUALIFYING[task]
    pairs: dict[tuple[str, str], None] = {}
    folder = snapshot / "ledgers"
    if not folder.exists():
        return {"pairs": []}
    for path in sorted(folder.glob("*.json")):
        ledger = json.loads(path.read_text())
        for call in ledger.get(listing, []):
            for item in call.get(field, []):
                pairs[(item["a"], item["b"])] = None
    return {"pairs": [{"a": a, "b": b} for a, b in pairs]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--tag", default="task0")
    args = parser.parse_args()

    os.environ["UV_NO_CONFIG"] = "1"
    runner = _runner()
    from nanoagent.plugin import sandbox
    from nanoagent.plugin.manifest import load_manifest
    from nanoagent.plugin.runtime import call_tool
    from nanoagent.plugin.verifier import verify_task

    sandbox._kind = "none"
    runner.seatbelt_like_env()

    runs = {r["run_id"]: r for r in map(json.loads, open(RAW / f"{args.tag}.runs.jsonl"))}
    # Only attempts of finished runs (a run killed midway has no run line; see analysis/derive.py).
    attempts = [a for a in map(json.loads, open(RAW / f"{args.tag}.attempts.jsonl"))
                if not a.get("submitted") and a["run_id"] in runs]
    last_attempt = {}
    for a in map(json.loads, open(RAW / f"{args.tag}.attempts.jsonl")):
        last_attempt[a["run_id"]] = max(last_attempt.get(a["run_id"], -1), a["attempt_index"])

    manifests, references = {}, {}
    out_path = ROOT / "logs" / "jsonl" / f"{args.tag}.counterfactual.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w") as out:
        for a in attempts:
            run = runs[a["run_id"]]
            base = {k: a[k] for k in ("run_id", "attempt_index", "instance", "model", "trial", "task", "failure_reason", "reached_last_step_prompt", "steps")}
            if a["task"] not in QUALIFYING or not a.get("arguments_match_expected", True):
                out.write(json.dumps({**base, "estimable": False, "why": "no ledger of qualifying items" if a["task"] not in QUALIFYING else "arguments differ from the instance"}) + "\n")
                continue
            folder = RAW / "workspaces" / a["run_id"]
            snapshot = folder / f"attempt{a['attempt_index']}"
            source = "attempt_snapshot"
            if not snapshot.exists():
                if a["attempt_index"] != last_attempt[a["run_id"]]:
                    out.write(json.dumps({**base, "estimable": False, "why": "trial-1 run: only the final workspace was kept"}) + "\n")
                    continue
                snapshot, source = folder, "run_end_ledgers"
            sha = run["plugin_sha256"][:32]
            if sha not in manifests:
                manifests[sha] = load_manifest(next(p for p in (INSTALLS / sha).iterdir() if (p / "nanoagent.yaml").exists()))
            manifest = manifests[sha]
            arguments = {k: v for k, v in a["arguments"].items()}
            key = (sha, json.dumps(arguments, sort_keys=True))
            if key not in references:
                with tempfile.TemporaryDirectory(prefix="cf-reference-") as scratch:
                    references[key] = call_tool(manifest, manifest.task(a["task"]).reference, arguments, workspace=Path(scratch))
            output = submission(snapshot, a["task"])
            with tempfile.TemporaryDirectory(prefix="cf-workspace-") as ws:
                for sub in ("ledgers", "candidates"):
                    if (snapshot / sub).exists():
                        shutil.copytree(snapshot / sub, Path(ws) / sub)
                verdict = verify_task(manifest, a["task"], arguments, output, references[key], Path(ws))
            out.write(json.dumps({
                **base, "estimable": True, "source": source, "submitted_pairs": len(output["pairs"]),
                "valid": verdict.valid, "score": getattr(verdict, "score", None), "message": verdict.message,
                "details": getattr(verdict, "details", None),
            }, default=str) + "\n")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    sys.exit(main())
