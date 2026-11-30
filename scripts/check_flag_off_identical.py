#!/usr/bin/env python
"""Check that with the cap-aware flags off the harness sends exactly the requests it sent before.

Runs the same scripted scenarios against two NanoAgent source trees, the unmodified commit and the
working tree, and compares every request the backend receives (messages and tools, serialized as
JSON with sorted keys) and each run's outcome. No model is called: a fake backend answers with
fixed `Response`s, including replies cut off at the cap (finish_reason "length", or 2048 completion
tokens reported as "tool_calls"), which is where the flags would change behaviour if they leaked.

    harness/nanoagent/.venv/bin/python scripts/check_flag_off_identical.py

It extracts the unmodified tree with `git archive <base>` into a temporary folder (default base:
the commit the harness branch started from, 18945471), runs this script once per tree in a child
process with that tree first on PYTHONPATH, and prints the comparison. Exit status 0 = identical.
Scenarios:
  agent-*  core Agent through runtime.model.Model (the path RUSH Lab's task agent uses)
  web-*    the web app, a plugin's agent task, as RUSH Lab runs one (default config, and in the
           working tree also with the flags written out as false)
In the working tree each scenario also runs with the flags ON, as a control that the comparison
does detect a change (those rows are expected to differ, and do not count as failures).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "harness"
PYTHON = HARNESS / "nanoagent" / ".venv" / "bin" / "python"
BASE = "18945471"
CAP = 2048


# ----------------------------------------------------------------------------------------------
# Child: run the scenarios against whichever nanoagent is first on sys.path
# ----------------------------------------------------------------------------------------------

def _responses(script: list[dict[str, Any]]):
    from nanoagent.inference.types import Response, ToolCall

    out = []
    for r in script:
        out.append(Response(
            text=r.get("text"), reasoning=r.get("reasoning"),
            tool_calls=[ToolCall(id=c[0], name=c[1], arguments=c[2]) for c in r.get("calls", [])],
            usage={"prompt_tokens": 100, "completion_tokens": r.get("completion", 50), "total_tokens": 100 + r.get("completion", 50)},
            cost=0.0, finish_reason=r.get("finish", "tool_calls" if r.get("calls") else "stop"),
        ))
    return out


class FakeBackend:
    """Answers each generate() with the next scripted Response and records the request."""

    def __init__(self, script: list[dict[str, Any]] | None = None, policy=None) -> None:
        self.script = _responses(script or [])
        self.policy = policy
        self.requests: list[str] = []

    async def generate(self, messages, *, tools=None, on_delta=None):
        self.requests.append(json.dumps({"messages": messages, "tools": tools}, sort_keys=True, default=str))
        if self.policy is not None:
            return _responses([self.policy(messages, tools)])[0]
        # Past the end of its script (only the flags-on control gets there) it answers in text.
        return self.script.pop(0) if self.script else _responses([{"text": "done"}])[0]

    async def answer(self, messages, *, name, schema):  # not used by these scenarios
        raise NotImplementedError


AGENT_SCENARIOS: dict[str, list[dict[str, Any]]] = {
    # probe, submit, answer
    "agent-normal": [
        {"calls": [("c1", "probe", '{"value": "a"}')]},
        {"calls": [("c2", "submit", '{"value": "a"}')]},
        {"text": "done"},
    ],
    # a reply cut off with no tool call (finish_reason length), as in Task 0's failure (a)
    "agent-cut-no-call": [
        {"calls": [("c1", "probe", '{"value": "a"}')]},
        {"reasoning": "r" * 5000, "text": "planning", "completion": CAP, "finish": "length"},
    ],
    # a reply cut inside its tool call, reported as "tool_calls" with 2048 tokens: retried twice
    "agent-cut-in-call": [
        {"calls": [("c1", "probe", '{"value": "a')], "completion": CAP, "reasoning": "x" * 3000},
        {"calls": [("c1", "probe", '{"value": "a')], "completion": CAP, "reasoning": "x" * 3000},
        {"calls": [("c1", "probe", '{"value": "a')], "completion": CAP, "reasoning": "x" * 3000},
        {"calls": [("c2", "probe", '{"value": "b"}')]},
        {"text": "done"},
    ],
    # never submits: reaches the last step with every tool, then answers in text
    "agent-last-step": [
        {"calls": [(f"c{i}", "probe", '{"value": "a"}')]} for i in range(5)
    ] + [{"text": "best guess"}],
    # cut off on the last step itself
    "agent-last-step-cut": [
        {"calls": [(f"c{i}", "probe", '{"value": "a"}')]} for i in range(5)
    ] + [{"calls": [("s", "submit", '{"value": "a')], "completion": CAP}] * 3,
}


def run_agent_scenarios(tree_has_flags: bool) -> dict[str, Any]:
    from nanoagent.core.tool import Tool
    from nanoagent.runtime.model import Model
    from nanoagent.web.plugin_agent import task_agent
    from types import SimpleNamespace

    class Probe(Tool):
        """Look something up."""
        NAME = "probe"
        PARAMETERS = {"type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"]}

        def run(self, value: str) -> str:
            return f"probed {value}"

    class Submit(Tool):
        """Submit the result."""
        NAME = "submit"
        PARAMETERS = {"type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"]}

        def run(self, value: str) -> str:
            return "submitted"

    limits = SimpleNamespace(max_steps=6, cost_limit=0.10, token_limit=65536, context_window=None, hooks=[])
    out: dict[str, Any] = {}
    variants = {"default": {}}
    if tree_has_flags:
        variants["explicit-false"] = {"recover_truncation": False, "submit_at_last_step": False}
        variants["control-on"] = {"recover_truncation": True, "submit_at_last_step": True}
    for name, script in AGENT_SCENARIOS.items():
        for variant, flags in variants.items():
            backend = FakeBackend(script)
            model = Model(backend) if not tree_has_flags else Model(backend, max_tokens=CAP)
            agent = task_agent(model, limits, **flags)("You are a task agent.")
            agent.add_tool(Submit())
            # the task agent has no tools of its own; give it probe as a plugin's tool would be
            agent.add_tool(Probe())
            result = asyncio.run(agent.run("Run the task."))
            out[f"{name}/{variant}"] = {
                "requests": backend.requests,
                "stop_reason": str(result.stop_reason), "steps": result.steps,
                "tool_calls": [(c["name"], c["is_error"]) for c in result.tool_calls],
                "answer": result.answer,
                "messages": json.dumps(result.messages, sort_keys=True, default=str),
            }
    return out


def run_web_scenarios(tree: Path, tree_has_flags: bool, scratch: Path) -> dict[str, Any]:
    """The echo plugin's agent task through the web app (test/test_web_plugins.py's fixtures)."""
    sys.path.insert(0, str(tree / "test"))
    os.chdir(tree)
    from starlette.testclient import TestClient

    from nanoagent.plugin import install
    from nanoagent.runtime.config import load_config_args
    from nanoagent.runtime.model import Model
    from nanoagent.web.app import create_app
    from nanoagent.web.config import WebConfig
    import test_web_plugins as fixtures

    install.SYNC = ("true",)
    os.environ["NANOAGENT_API_TOKEN"] = fixtures.TOKEN

    def policy(messages, tools):
        """The chat calls echo-agent; its agent is cut off once, then echoes until the last step,
        where it is cut off inside a submit call."""
        names = sorted(t["function"]["name"] for t in tools or [])
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        if "submit" in names:
            users = [m for m in messages if m["role"] == "user"]
            if len(users) == 1 and not tool_msgs and not any(m["role"] == "assistant" for m in messages):
                return {"reasoning": "plan " * 2000, "text": None, "completion": CAP, "finish": "length"}
            return {"calls": [(f"e{len(tool_msgs)}", "echo", '{"value": "hi"}')]}  # unique ids, as providers give
        if not tool_msgs:
            return {"calls": [("t", "echo-agent", '{"value": "hi"}')]}
        return {"text": "done"}

    out: dict[str, Any] = {}
    variants = {"default": []}
    if tree_has_flags:
        variants["explicit-false"] = ["cap_aware=false", "recover_truncation=false", "submit_at_last_step=false"]
        variants["control-on"] = ["cap_aware=true"]
    for variant, overrides in variants.items():
        base = scratch / "web"
        if base.exists():
            import shutil
            shutil.rmtree(base)
        (base / "workspaces").mkdir(parents=True)
        config = load_config_args(WebConfig, [
            "web_cfg=deploy/railway/nanoagent.yaml", "packages=[]", f"workspaces={base / 'workspaces'}",
            f"installs={base / 'installs'}", f"uv_cache={base / 'uv-cache'}", f"plugin_python={sys.executable}",
            "host=127.0.0.1", "sandbox=none", *overrides,
        ])
        backend = FakeBackend(policy=policy)
        model = Model(backend) if not tree_has_flags else Model(backend, max_tokens=CAP)
        client = TestClient(create_app(config, plugin_model=model), headers={"Authorization": f"Bearer {fixtures.TOKEN}"})
        fixtures._install_with_agent_task(client, base)
        with client.stream("POST", f"{fixtures.runs(client)}/runs", json={"input": "echo hi with the agent"}) as response:
            events = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]
        tools = [e for e in events if e["type"] == "tool"]
        out[f"web-agent-task/{variant}"] = {
            "requests": backend.requests,
            "tool_outputs": [e["output"] for e in tools],
            "terminal": [e["type"] for e in events if e["type"] in ("done", "error")],
        }
    return out


def child(tree: Path, out_path: Path, scratch: Path) -> None:
    import nanoagent.core.agent as agent_module

    assert Path(agent_module.__file__).resolve().is_relative_to(tree.resolve()), agent_module.__file__
    has_flags = hasattr(agent_module, "_TRUNCATION_PROMPT")
    result = {"tree": str(tree), "has_flags": has_flags, **run_agent_scenarios(has_flags)}
    result.update(run_web_scenarios(tree, has_flags, scratch))
    out_path.write_text(json.dumps(result, sort_keys=True))


# ----------------------------------------------------------------------------------------------
# Parent: extract the base tree, run both, compare
# ----------------------------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default=BASE)
    parser.add_argument("--child", nargs=3, metavar=("TREE", "OUT", "SCRATCH"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        child(Path(args.child[0]), Path(args.child[1]), Path(args.child[2]))
        return

    with tempfile.TemporaryDirectory(prefix="flag-off-check-") as tmp:
        tmp = Path(tmp)
        base_root = tmp / "base"
        base_root.mkdir()
        archive = subprocess.run(["git", "-C", str(HARNESS), "archive", args.base, "nanoagent"], capture_output=True, check=True).stdout
        subprocess.run(["tar", "-x", "-C", str(base_root)], input=archive, check=True)
        trees = {"base": base_root / "nanoagent", "work": HARNESS / "nanoagent"}
        results = {}
        for name, tree in trees.items():
            home = tmp / f"home-{name}"
            home.mkdir()
            env = {**os.environ, "PYTHONPATH": str(tree / "src"), "HOME": str(home), "UV_NO_CONFIG": "1"}
            out = tmp / f"{name}.json"
            subprocess.run([str(PYTHON), str(Path(__file__).resolve()), "--child", str(tree), str(out), str(tmp / f"scratch-{name}")],
                           env=env, check=True, cwd=tmp)
            results[name] = json.loads(out.read_text())
        base, work = results["base"], results["work"]
        assert not base["has_flags"] and work["has_flags"], "the base tree must be the unmodified one"
        failures = 0
        total_requests = 0
        controls_same: list[str] = []
        for key in sorted(k for k in work if "/" in k):
            scenario = key.split("/")[0] + "/default"
            reference = base[scenario]
            same = {field: work[key][field] == reference[field] for field in reference}
            n = len(work[key]["requests"])
            total_requests += n
            digest = hashlib.sha256("".join(work[key]["requests"]).encode()).hexdigest()[:12]
            ok = all(same.values())
            control = key.endswith("/control-on")
            if not control:
                failures += not ok
            elif ok:
                controls_same.append(key)
            print(f"{'IDENTICAL' if ok else 'DIFFERENT'}{' (control, flags ON)' if control else ''}  {key:34} vs base {scenario:28} requests={n:2} sha256={digest} "
                  + ("" if ok else f"differs in {[f for f, s in same.items() if not s]}"))
        print(f"\n{total_requests} requests compared; {failures} flag-off scenario(s) differ from the base")
        print("flags-on controls identical to the base (expected only where no reply is cut off and no last step is reached): "
              + (", ".join(controls_same) or "none"))
        sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
