# NOTES

## 2026-11-28: Phase 0 reconnaissance

Done
- Harness: RUSH-LAB/nanoagent (Python 3.12, nanoagent 0.7.0), cloned to `harness/`, branch `production`, commit 18945471 (2026-11-22). `~/nanoagent` (ace92ec) is older; the agent loop and task runner path are unchanged between them for our purposes.
- RUSH Lab desktop launches `python -m nanoagent web web_cfg=deploy/railway/nanoagent.yaml run_models=true include_reasoning=true` (helpinghands/src/runner/lab.mjs). Plugin prompts run on NanoAgent's own loop (profile app-deepseek), not PI.
- Defaults (deploy/railway/nanoagent.yaml): deepseek/deepseek-v4-flash-0731 on OpenRouter, temperature 0.0, max_tokens 2048, max_retries 2; agent max_steps 6, cost_limit $0.10, token_limit 65,536. The same limits apply to the outer chat agent and to each task's inner agent (web/plugin_agent.py task_agent).
- Two loops: outer chat agent whose tools are the plugin's tasks (TaskTool) -> run_task -> inner Agent with the task's tools + `submit`. The reference (`exact_*`/`pin_*`) runs before in a scratch dir and is never a tool of the inner agent.
- Cut-off path: backend Response has `finish_reason` (inference/backends/sglang.py), but runtime/model.py `_to_reply` drops it, so core/agent.py cannot see a cut-off. A reply without a tool call is the final answer (StopReason.ANSWER); run_task raises TaskNotSubmitted; the outer agent gets a tool error and may call the task again in the same workspace (ledgers persist).
- core/agent.py appends `_LAST_STEP_PROMPT` ("Do not call any tools...") on step max_steps; with max_steps 6 the inner agent's 6th turn is told not to call tools, so a submit not made by step 5 cannot happen.
- usage records prompt/completion/total/cached tokens (profiler.normalize_usage).
- All 10 plugin test suites pass (yi10_1..5: 77/100/123/103/93; gapmap normalize/clusters/venn/benchmark/rater: 136/125/110/172/162).

Open questions
- OPENROUTER_API_KEY is not set in this shell.
- Second model for Task 0.
- Run mode for Task 0: full RUSH Lab path (outer + inner) vs inner task only.

## 2026-11-28: Task 0 preparation (no API calls yet)

Findings
- RUSH Lab app runs are pinned to one model: helpinghands/src/server/ai-settings.js `MODEL = {openrouter, deepseek/deepseek-v4-flash-0731}` ("every run, of every use, is on MODEL"); routes/ai.js refuses `appId` combined with `model`. GPT-OSS cannot be chosen for an app run in the GUI. The local NanoAgent server (run_models=true) does accept another `model` on the same endpoint.
- App request body (routes/ai.js composeRequest + ai-settings.js forRun): `{input: prompt, messages: <session history>, model: {openrouter, deepseek-v4-flash-0731}, settings?: member behaviour (temperature, max_tokens, max_steps, cost_limit), instructions?: member AI instructions}` to `POST /v1/workspaces/{run id}/installs/{sha256}/runs`.
- Because `model` is always sent, cost is priced from the PI catalog (web/app.py prices_of): 0731 at $0.05/$0.10 per M, not the yaml's $0.065/$0.18. cost_limit $0.10 uses these prices.
- PI catalog (pi-ai 0.84.4, openrouter): openai/gpt-oss-120b $0.037/$0.17, openai/gpt-oss-20b $0.03/$0.13, ctx 131,072. OpenRouter routes across providers with very different prices (120b: $0.03-0.35 in, $0.15-0.95 out; 20b: $0.017-0.20 / $0.085-0.30; 0731: $0.045-0.44 / $0.136-1.32).
- concept-normalize: 3 datasets (small 8 papers/40 kw, standard 8/24, edge-cases 8/23) x strip_plurals {false,true} = 6 instances. Its larger 58- and 39-keyword datasets were removed to fit the cap, so in Task 0 it may not get cut off at all.
- Total instances: 4+4+4+4+6 = 22, so 3 trials = 66 runs per model.

Open questions
- Appendix B text of the milestone report (instance messages) is not on this machine.
- Second model decision (GUI cannot select GPT-OSS).

## 2026-11-29: runner built, smoke test

Done
- harness/nanoagent: `uv sync --frozen --extra web`; js/pi-runner: `npm ci` (builds dist/, PI catalog works: 1,290 models).
- scripts/instances.json: 22 instances with expected task inputs; `message` null until Appendix B arrives.
- scripts/run_matrix.py: in-process `nanoagent web` app from deploy/railway/nanoagent.yaml with lab.mjs overrides, plugin installed by pack + PUT /v1/installs, each run POST /v1/workspaces/<run id>/installs/<sha>/runs with the GUI body. Passive recorder wraps ChatBackend.generate/_consume_stream/_to_response/_create_with_retry, Agent.run, TaskTool.run. Writes runs/attempts/calls JSONL, events, and each run's ledgers. State in `.state/` (git-ignored).
- Sandbox: `none`. This machine's /usr/bin/bwrap lacks --clearenv, and the desktop app only has seatbelt (macOS) and appcontainer (Windows). The sandbox confines the plugin process only; prompts, tools and model settings are unchanged.
- Smoke run (logs/smoke, not raw): app, install and recorder work; OpenRouter answered 401 "API key expired" on the first request. Recorded as a failed run, as intended.

Open questions
- The key in ~/.config/openrouter.env is rejected as expired.
- Appendix B text; second model decision.

## 2026-11-29: instance messages

- Appendix B of COMP580_milestone_yi10.pdf (p.14-15) gives the exact RUSH Lab message for every yi10 instance; the 16 used here (plugins 1, 2, 3, 5) are copied verbatim into scripts/instances.json (PDF line wraps joined with one space).
- Midterm Milestone.pdf (yt52) lists concept-normalize inputs only, no messages. Proposed in the same style (`Run canonicalize-concepts with dataset <d>, strip_plurals <bool>.`), stored as `message_proposed`, `message` still null until approved.
- Milestone live baseline (Appendix C, DeepSeek V4 Flash 0731, Oct 31 - Nov 1): plugin 1 3 valid / 1 invalid; plugin 2 2 / 1 / 1 never completed (acl-full); plugin 3 1 / 1 / 2 never completed (acl-small both); plugin 5 4 / 0 / 0. concept-normalize (yt52): 6/6 valid, standard-true and edge-cases-true needed 2 attempts.
- OpenRouter key replaced 14:17 and checked with /api/v1/key (HTTP 200, limit $8, $6.75 left, expires 2027-02-18). No model call made after the 14:06 smoke test.

## 2026-11-29: Task 0 trial 1, aborted start and restart

- First start: all 8 runs failed at NanoAgent's plugin launch check (`uv lock --check --offline`) because the runner inherited this server's global uv config (exclude-newer), as in milestone finding 1. No inner model call happened; 12,856 outer tokens, $0.0007. Logs kept unedited in logs/aborted/2026-11-29_task0_uv-global-config/ (README explains). Not baseline data.
- Fix: run_matrix.py sets UV_NO_CONFIG=1 (a member's machine has no global uv config). Plugin installs in .state/ cleared and redone. Restarted trial 1 (44 runs, DeepSeek V4 Flash 0731 + gpt-oss-120b).
- Models decided: DeepSeek V4 Flash 0731 (app default) and openai/gpt-oss-120b (script-only; GUI cannot select it). concept-normalize messages approved.
- Second start failed the same way (5 runs, 7,654 tokens, $0.0005; logs/aborted/.../restart2/). Real cause: under sandbox=none NanoAgent launches the plugin with mcp get_default_environment() (real HOME, no UV_CACHE_DIR), so the runner's UV_NO_CONFIG never reached it. Fix: run_matrix.py seatbelt_like_env() wraps plugin.sandbox.launch to give each launch a fresh HOME/TMPDIR and UV_CACHE_DIR inside it, UV_LINK_MODE=copy, UV_PYTHON_DOWNLOADS=never, as _seatbelt does on the desktop app (no file/network confinement). Verified offline before restarting: launch check 0/5 -> 5/5, and a real describe_collection call returns. Third start of trial 1 launched.

## 2026-11-29: Task 0 trial 1 done (44 runs, logs/raw/task0.*)

- Valid: DeepSeek 17/22, gpt-oss-120b 12/22. Controls (yi10_5) 8/8 valid in 1 attempt, no cut-off. No HTTP errors.
- Cut-off = completion_tokens >= max_tokens (2048) or finish_reason "length". 5 gpt-oss and 1 DeepSeek replies hit 2048 mid tool call (broken JSON args) but the provider (Crusoe, AkashML, BaseTen, Wafer) reported finish_reason "tool_calls"; finish_reason alone undercounts. run_matrix.py now records cut_off by both, plus cut_off_in_tool_call; trial 1 records use the old field, so analysis must recompute from calls.jsonl. All 34 cut replies are inner-agent replies.
- DeepSeek: 15 cut replies in 8 runs, 35% of its tokens in cut attempts; cut replies are 98% reasoning. All 5 failures involve cut-offs (4 every attempt cut; acl-small-k10 2 cuts then verifier_invalid score 0).
- gpt-oss: 19 cut replies in 7 runs, 24% of tokens in cut attempts (concept-normalize hit hardest: small-true 5/5 attempts cut). Main other failure: 14 attempts stopped_without_submit, 12 of them at step 6 = reached _LAST_STEP_PROMPT, i.e. ran out of steps (5 tool steps then forbidden to submit), not a free choice to stop. Then the outer agent re-calls the task with an invented `submit: true` argument, refused as invalid input (6 attempts, error:ValueError).
- Input chars: system 29-31%, tool schemas 31%, earlier reasoning re-sent 17-19%, tool results 14-15%. Output chars: reasoning 84-86%. Outer agent about 11% of prompt tokens.
- Spend: key balance 6.7477 -> 6.6255 = $0.122 for trial 1 plus the two aborted starts; catalog price says $0.067, so actual is about 1.8x catalog.
- Open: budget left unused per run (needs per-plugin ledger parsing); max_steps exhaustion matters for the premature-stop design since recovery turns count as steps.

## 2026-11-29: cut-off measurement, how it was fixed (for the report's reliability section)

- Trial 1 recorder: a reply was "cut off" iff the provider's finish_reason == "length" (calls.jsonl field `cut_off`, run/attempt fields `cutoff_replies`, `tokens_if_cut_attempt`).
- Found in trial 1 analysis: every finish_reason=="length" reply has exactly 2048 completion tokens (28 replies, both models), but 6 more replies also have exactly 2048 completion tokens, carry a tool call whose arguments are not valid JSON (unterminated string / missing delimiter at 157-1065 chars), and were reported with finish_reason "tool_calls". Providers: gpt-oss Crusoe 3, AkashML 1, BaseTen 1; DeepSeek Wafer 1. The harness logged them as "malformed tool call; retrying". So finish_reason alone undercounts cut-offs (28 vs 34).
- No reply with finish_reason "length" had < 2048 tokens, so the cap test does not add false positives here.
- Definition used from now on: cut off iff completion_tokens >= max_tokens (2048, the request's own cap) or finish_reason == "length"; `cut_off_in_tool_call` marks the ones that stopped inside a tool call.
- Raw logs are not edited. Trial 1 lines keep the old fields; analysis recomputes cut-offs for all trials from calls.jsonl `usage.completion_tokens`. run_matrix.py records both from trial 2 on (`max_tokens`, `cut_off`, `cut_off_in_tool_call`, `cutoff_replies_in_tool_call`).
- Also from trial 2 on: a copy of the workspace after each inner attempt (logs/raw/workspaces/<run_id>/attempt<k>/), copied after the attempt ends so the agent never sees it; used to score what a (b)-type attempt could have submitted.
- Side note: some providers (e.g. BaseTen) report reasoning_tokens 0 for gpt-oss, so reasoning shares are computed from reasoning text length, not from usage.reasoning_tokens.

## 2026-11-29: Task 0 complete (3 trials, 132 runs) -> Checkpoint B

- Tables: analysis/tables/task0.summary.md (python3 analysis/task0_summary.py, after analysis/counterfactual_submit.py). Spend: trials 2-3 $0.259 (balance 6.6255 -> 6.3663); Task 0 total about $0.38 incl. aborted starts.
- Success rule tightened in analysis: a run succeeds only if a valid attempt used the instance's own inputs. One gpt-oss run (yi10_1 nlp-large trial 2) passed only after the outer agent raised budget 3000 -> 20000; counted as failure. 25 attempts had changed inputs (19 an invented `submit: true`, others `acl_small`, threshold as number, empty/wrapped input, budget 10 or 20000); all from gpt-oss.
- Success: DeepSeek 49/66, gpt-oss 37/66. Controls yi10_5 24/24, 1 attempt, no cut-off.
- Failed runs by cause (a cut-off / b last step without submit / c other): DeepSeek 16/0/1; gpt-oss 14/7/8.
- (a) cut replies come at request 2-3 of the attempt, after 1-2 tool calls (planning the rest). Valid attempts take 3-6 steps (DeepSeek: 19 at 3, 10 at 6).
- (b) counterfactual (ledger contents scored by the plugin verifier): 16 of 26 estimable, 4 would be valid (DeepSeek nlp-small t3; gpt-oss edge-cases-0.90 t3, acl-full-k55 t3 0.973, acl-small-p50-empty t2 empty answer); others recall 0.21-0.88 with budget mostly spent. gpt-oss runs with a (b) attempt then spent 430,032 tokens in later attempts; 3 of 12 later passed.
- Cached share of input: DeepSeek 60% (inner 63%), gpt-oss 37% (inner 39%); by provider 0% (Amazon Bedrock) to 74% (Crusoe).
- 2 gpt-oss attempts failed on provider errors (BaseTen HTTP 500 "unexpected tokens remaining in message header"); counted as failures. run-level http_errors counted only 1 of them (streamed upstream error); note for the report.

## 2026-11-29: Phase 2 skipped (user decision)

- Phase 2 (larger datasets) skipped; plugins are not changed. Reason: the existing 22 instances already fail often enough at baseline (DeepSeek 17/66 runs failed, 16 of them from cut-offs; gpt-oss 29/66), and 9 instance x model cells fail in all 3 trials, so there is room to measure an improvement without new data. Keeps the evaluation set identical to the milestone instances.
- Main experiment set by user: 5 trials per cell, 22 instances x 2 models x 2 harnesses x 5 = 440 runs, baseline and cap-aware interleaved in time.
- Primary metrics (user): success rate (excluding passes on inputs the outer agent changed), total tokens per success (cached reported separately), latency; extra input tokens reported openly. Failure class (d) added: cut off inside the submit call at the last step.

## 2026-11-29: submit-only last step, probe of tools vs tool_choice (scripts/probe_tool_choice.py, logs/probe/tool_choice.jsonl)

- 48 requests, $0.0079. 6 providers per model, provider pinned (allow_fallbacks false, require_parameters true), temperature 0, max_tokens 2048, yi10_1 instructions, transcript at the last step.
- A (tools = [submit] only): submit called with valid JSON on 12/12 providers.
- B (all tools + tool_choice named submit) and C (submit only + tool_choice required): DeepSeek 6/6 providers honored both. gpt-oss: BaseTen, AkashML, Amazon Bedrock, Crusoe returned HTTP 404 ("Filter by Tool Compatibility removed ..."): OpenRouter removes them for tool_choice although their endpoint listing says tool_choice is supported. Parasail honored; CoreWeave accepted but returned no tool call.
- So tool_choice would route gpt-oss's last step to other providers than the rest of the run (and than the baseline), or fail. Choice: A. Cost of A: withdrawing tools changes the prompt prefix, so the last-step request loses the prompt cache on most DeepSeek providers (e.g. Cohere 0/1302 cached vs B 1536/1569).

## 2026-11-29: Phase 3, cap-aware harness implemented (not run on the API yet)

Decisions (user, after the plan review):
- Two flags, one per pillar, plus an alias: `recover_truncation`, `submit_at_last_step`, `cap_aware` (= both). WebConfig fields, default false, CLI `cap_aware=true`. Inner task agent only; the outer chat agent is unchanged (0 outer cut-offs in Task 0).
- Main experiment: baseline vs both ON (`--variants baseline cap_aware`). Afterwards, if the balance allows, one-flag-only ablations (`recover_only`, `submit_only`) with 3 trials each.
- Fixed texts and the tail length are frozen now, before any main-experiment result, and will not be tuned on its results:
  - recovery message: `The previous reply reached the length limit before a tool call. Make one tool call now, with brief reasoning.`
  - last-step message: `This is the last step. Only submit is available.` (same as the tool_choice probe)
  - kept tail of a cut-off reply: last 1,000 characters of its reasoning (and of its text, if any).
- Why 1,000 characters: Task 0's cut-off replies carry median 7,231 (DeepSeek, 52 replies) and 7,767 (gpt-oss, 46) reasoning characters, about 3.5-3.8 characters per token. 1,000 characters is about 270 tokens, 13% of the 2,048 cap and about 14% of a cut reply: enough to keep the plan's last step or two (what the model was about to do), small enough that re-sending it cannot use up the next reply's room. Chosen from the cap and these lengths only, before any cap-aware run.
- A reply counts as cut off if finish_reason is "length" or completion_tokens >= max_tokens (same rule as the analysis). Recovery also covers a reply cut inside its tool call whose calls are all malformed (instead of the harness's same-context re-query, which tends to be cut the same way). No recovery on the last step.
- Extra records for the "did submitting at the last step stop a useful retry?" check: per attempt `reached_final_submit_step`, `submitted_at_final_step`, `recoveries`, verifier result (as before), `later_attempts_in_run` (how many times the outer agent called the task after it). To count: attempts submitted at the last step, invalid, with no later attempt; compare with Task 0's (b) attempts, after which gpt-oss re-called and passed 3 of 12.
- Failure class (d) `cut_off_in_final_submit`: not submitted, and the submit-only last request was cut off.

Provider pin (user): DeepSeek -> Baidu, gpt-oss -> Crusoe; backups Cohere, Parasail. scripts/run_matrix.py `--pin`/`--backup` adds `provider: {order: [P], allow_fallbacks: false}` to every request of that model in every variant (the one change it makes to requests). Outage rule, fixed before the run (PIN_RULE in run_matrix.py):
- A request that fails before any output with HTTP 404/408/429/500/502/503/504 (after the backend's own 2 retries), or "No endpoints found", marks its run infrastructure-affected (`infra_affected`, `infra_errors`). The run stays in the logs.
- If that run is not valid, its cell is queued once more at the end (`requeued_from` on the new run). Report the count separately.
- If a model's runs are infrastructure-affected without a break for 60 minutes, its pin switches to the backup for both variants for the rest of the matrix; logged in `<tag>.pins.jsonl`.

Harness changes (harness/ branch `cap-aware`, from production 18945471; not committed):
- core/agent.py: `Reply.finish_reason`, `Reply.truncated`; `Agent(recover_truncation=, submit_at_last_step=, final_tool=)`; the two behaviours in `Agent.run`; texts `_TRUNCATION_PROMPT`, `_FINAL_TOOL_PROMPT`, `_TRUNCATION_TAIL_CHARS`.
- runtime/model.py: `Model(backend, max_tokens=)`, `_to_reply` sets `truncated`.
- web/config.py: the three flags. web/plugin_agent.py: `task_agent(..., recover_truncation=, submit_at_last_step=)`, `final_tool=SUBMIT`.
- test/test_cap_aware.py: 26 tests (fake models, no API).

Checks:
- New tests 26/26 pass. Full suite (excluding acceptance/ and uploaded/): 366 passed, 9 skipped, 4 failed; the same 4 fail on the unmodified commit (3 bwrap `--clearenv` sandbox tests, 1 codex adapter reaping test). Tests need HOME pointed at an empty folder on this server (its ~/.config/uv/uv.toml breaks `uv lock --check`, as in Task 0); pytest 9.2.0 and pytest-asyncio 1.5.0 were installed into harness/nanoagent/.venv for this.
- Flag off = unmodified: scripts/check_flag_off_identical.py runs 6 scenarios (normal, cut-off without tool call, cut inside a tool call, last step, cut on the last step, a plugin agent task through the web app) on the unmodified tree (git archive 18945471) and on the working tree, with the flags absent and written out as false: all 87 requests (messages + tools as JSON) and outcomes identical. Control: with the flags on, every scenario with a cut-off or a last step differs (the check does detect changes). Output in logs/probe/flag_off_check.txt.
- scripts/smoke_runner_offline.py: run_matrix.py end to end with a scripted fake OpenAI client (no API): variants interleaved, pins on every request, baseline failure (a), cap-aware 5 recoveries then submit-only last step, (d) when the final submit is cut, `later_attempts_in_run`; with `--infra` an injected HTTP 503 run is marked and re-queued once. All checks pass.

Logs (user): logs/raw/ is not committed. analysis/derive.py is the only step reading logs/raw/; it writes logs/jsonl/<tag>.{runs,attempts,calls,ledgers,counterfactual,pins}.jsonl, and analysis/ scripts read only logs/jsonl/. task0.summary.md regenerated from logs/jsonl/ is byte-identical to the one made from logs/raw/. logs/raw/ archived as logs/raw-task0.tar.gz (13 MB, from 225 MB). .gitignore: .state/, logs/raw/, logs/aborted/, logs/*.tar.gz, __pycache__/.

## 2026-11-29: before the main experiment

Existing harness tests that fail with AND without the change (for the PR description). Run on this server with `HOME=<empty dir> UV_NO_CONFIG=1 .venv/bin/python -m pytest test --ignore=test/acceptance --ignore=test/uploaded`: working tree 366 passed, 9 skipped, 4 failed. The same 4 fail on the unmodified commit 18945471 (extracted with `git archive`, run with the same venv and PYTHONPATH pointing at it):
- test/test_sandbox.py::test_the_sandbox_confines_a_process[bwrap]
- test/test_sandbox.py::test_the_sandbox_writes_only_where_it_is_given[bwrap]
- test/test_sandbox.py::test_the_verifier_runs_in_the_sandbox[bwrap]
  (all three: `bwrap: Unknown option --clearenv`, this machine's bubblewrap is too old)
- test/test_codex_adapter.py::test_stream_child_reaps_what_the_harness_leaves_running
So the change adds no failure. test/test_cap_aware.py: 26 passed.

pytest 9.2.0 / pytest-asyncio 1.5.0 were installed with `uv pip install` into harness/nanoagent/.venv only; harness pyproject.toml and uv.lock are unchanged (`git diff --quiet` on both).

Code provenance (user): every run line records `harness_commit`, `harness_dirty`, `repo_commit` (this repository), `repo_dirty`, `plugin_commit`, `plugin_dirty` (and `harness_diff_sha256`). run_matrix.py refuses to start when the harness or this repository has uncommitted changes (`git status --porcelain`, ignored files not counted; a repository with no commit counts as dirty); `--allow-dirty` is for offline smoke tests only.

OpenRouter balance before the main experiment: $50.09 (total_credits 94, total_usage 43.91; GET /api/v1/credits). Note: the last balance seen before (Checkpoint B) was $6.37, so credits were added or the key's account changed. Estimate with the pinned providers' prices (Baidu 0.045/0.136, Crusoe 0.05/0.25 per M tokens, cached tokens billed as full input as an upper bound) from Task 0 token use: baseline $0.0016 (DeepSeek) / $0.0022 (gpt-oss) per run, 220 baseline runs about $0.42; cap-aware at 2x about $0.83; 440 runs about $1.25, at 3x about $1.67.

### Running the main experiment, and resuming it

Start (inside tmux, so it survives a closed terminal; nohup works the same way):

    cd ~/comp580_final
    tmux new-session -d -s main 'harness/nanoagent/.venv/bin/python scripts/run_matrix.py \
      --models deepseek/deepseek-v4-flash-0731 openai/gpt-oss-120b --variants baseline cap_aware \
      --trials 5 --tag main \
      --pin deepseek/deepseek-v4-flash-0731=Baidu openai/gpt-oss-120b=Crusoe \
      --backup deepseek/deepseek-v4-flash-0731=Cohere openai/gpt-oss-120b=Parasail \
      2>&1 | tee -a logs/raw/main.console.log'
    tmux attach -t main     # watch; Ctrl-b d to detach

If it stops (crash, kill, reboot): run exactly the same command with `--resume` added. The cell order comes from the seed, so it is the same; every cell that has a line in logs/raw/main.runs.jsonl is skipped, and the rest run in the original order. A run's line is written last, so a run killed midway has none and runs again from a fresh workspace; the calls/attempts lines it may have left are dropped by analysis/derive.py (only runs with a run line count). An infrastructure-affected failure that was not re-run yet is queued again, and a provider switch in main.pins.jsonl stays in force. Do not change the code between the stop and the resume (the commit check would refuse a dirty tree; check that the commits in the new run lines match the earlier ones).

Checked offline (scripts/smoke_runner_offline.py, fake client, no API): started under nohup, `kill -9` during the 3rd of 4 runs (2 run lines, 2 attempts, 13 calls on disk, nothing from the killed run), `--resume` ran the 2 remaining cells including the killed one (4/4 runs, 24 calls, all checks pass), a second `--resume` found 0 to go.

## 2026-11-29: cost = sum of per-request charges (user)

- The key in ~/.config/openrouter.env is the course's shared key, so its balance difference is not our cost. Cost is recorded and reported as the sum of OpenRouter's charge for each request: `usage.cost` of the reply (streamed: the final usage chunk), read by the recorder because the harness's usage normalisation drops it; if a reply has none, GET /api/v1/generation?id=<gen id> `total_cost` after the run (metadata only, no model call). Per call: `cost_openrouter`, `cost_source` (response | generation), `cost_details`, `is_byok`. Per run: `cost_usd` (the sum), `cost_missing_requests`, `cost_failed_requests` (requests that raised; counted, cost taken as 0). `cost_usd_catalog` (harness estimate from list prices) kept only for comparison.
- Task 0 runs recorded only the catalog estimate; their real per-request cost can be backfilled from the generation ids in task0.calls.jsonl if needed for the report.
- The $50.09 balance seen before is the shared key's, not a budget of ours.

## 2026-11-29: first main start stopped (Baidu 429), DeepSeek moved to Cohere, infrastructure-failure rule tightened

What happened (logs/aborted/2026-11-29_main_baidu-429/, with README):
- The main experiment started at 20:27 with DeepSeek pinned to Baidu and gpt-oss to Crusoe (harness 8b4d0bb3, repo 61ea791). After 12 runs it was stopped by hand. All 6 DeepSeek runs failed on HTTP 429 "deepseek/deepseek-v4-flash-0731 is temporarily rate-limited upstream" (provider_error_code rpm_rate_limit_exceeded, limit_source upstream_provider_shared_pool): OpenRouter's own shared Baidu quota, not our request rate. 7 of 10 DeepSeek requests failed after the backend's retries (a few seconds). gpt-oss on Crusoe ran normally (6 runs, 3 valid). Cost $0.017 (sum of usage.cost).
- Why stopped rather than following the rule as it was: every DeepSeek cell would have failed within seconds and been queued again for up to an hour before the switch to the backup; and 429s inside a run fall more often on cap_aware, which sends more requests, which would bias the comparison against it. The near-total refusal was not the outage the rule was written for, so the decision went to the user.
- User decision: DeepSeek pinned to Cohere from the start, all 440 runs again; gpt-oss stays on Crusoe (backup Parasail). The 12 runs were moved to logs/aborted/. DeepSeek has no backup now: if Cohere fails for an hour, the matrix stops and is reported.

Cohere check before the start (user: 2-3 runs; `--only` matches by prefix, so it was 4 runs): yi10_2/acl-small-k10 and acl-small-k100-empty, baseline and cap_aware, `--allow-dirty`, out logs/probe/cohere-check/. 54 requests, all served by Cohere, 0 HTTP errors, 0 failed, cost recorded for all ($0.020 total), cached share 63%.

Infrastructure-failure rule, tightened by the user on 2026-11-29 BEFORE the main experiment's restart, i.e. not chosen after seeing any main-experiment result (the 12 aborted runs gave no harness comparison: DeepSeek all failed on 429, gpt-oss 6 runs). Text in run_matrix.py PIN_RULE:
- An attempt (inner or outer agent run) that ends because a model request failed on the provider side, whatever the model wrote, makes the run an infrastructure failure, also in the middle of a run and also if the run later passed. Provider side, after the backend's own retries: HTTP 404/408/409/429 or any 5xx, an upstream rate limit / "Provider returned error", "No endpoints found", connection/timeout/stream errors without a status. Not provider side: 400/401/403/413/422 (the request itself, e.g. the context-length rejection).
- Same for both variants. Such runs stay in the logs (`infra_affected` true, `counted_in_results` false), are left out of success and token totals, and their cell runs again at the end.
- A cell that is an infrastructure failure 3 times in a row is not tried again; the skip is logged (`cell_skipped` in <tag>.pins.jsonl) and reported.
- Report: infrastructure failures by model and variant, and per request (cap_aware sends more): per run `requests_failed_infra`, `http_attempts`, `http_attempts_failed_infra`; per call `infra_failed`.
- Checked offline (scripts/smoke_runner_offline.py --infra none|first|midrun|always): a first-request 503, a mid-run upstream 429 (run had done work), and a cell failing every time (3 tries, then skipped) all behave as above; --resume keeps skipped cells skipped and re-runs an infrastructure failure that was not re-run yet.

Start command (after the user commits these changes):

    tmux new-session -d -s main 'harness/nanoagent/.venv/bin/python scripts/run_matrix.py \
      --models deepseek/deepseek-v4-flash-0731 openai/gpt-oss-120b --variants baseline cap_aware \
      --trials 5 --tag main \
      --pin deepseek/deepseek-v4-flash-0731=Cohere openai/gpt-oss-120b=Crusoe \
      --backup openai/gpt-oss-120b=Parasail \
      2>&1 | tee -a logs/raw/main.console.log'

## 2026-11-30: main experiment finished (440 runs) -> Checkpoint C

- 440/440 runs, all on harness 8b4d0bb3 + repo 1c4c803, clean trees. DeepSeek all on Cohere, gpt-oss all on Crusoe. 0 infrastructure failures (1 failed HTTP attempt out of 4,384, recovered by the backend's retry), 0 skipped cells, no provider switch. Cost $1.14 (sum of usage.cost, none missing).
- 3 runs ended on the app's 180 s run timeout (DeepSeek baseline 1, DeepSeek cap_aware 1, gpt-oss baseline 1); not provider errors, counted as failures (class c). Task 0 had none.
- Tables: analysis/tables/main.results.md (analysis/derive.py --tag main, then analysis/make_plots.py --tag main). Figure not made yet: matplotlib is not installed (ask the user before installing).
- Headline: DeepSeek success 80/110 -> 87/110 (paired 7 vs 14, exact McNemar p 0.19), tokens/success -3%, cost/success equal, latency/success -16%. gpt-oss success 65/110 -> 63/110 (paired 16 vs 14, p 0.86), tokens/success -40%, cost/success -43%, latency/success -44%. Failure (a) 27 -> 0 and 21 -> 0, but most turn into (c) wrong submissions and (d); gpt-oss canonicalize-concepts 11/30 -> 7/30.

## Regenerating tables and figures (analysis venv)

matplotlib is in a separate project-local venv, `.venv-analysis/` (git-ignored). Its exact packages are
pinned in `requirements-analysis.txt` (committed). It is created from the harness venv's Python (3.12.15):

    UV_NO_CONFIG=1 uv venv .venv-analysis --python "$(readlink -f harness/nanoagent/.venv/bin/python)"
    UV_NO_CONFIG=1 uv pip install --python .venv-analysis/bin/python -r requirements-analysis.txt

(`UV_NO_CONFIG=1` because the server's global uv config breaks installs; `python3 -m venv
.venv-analysis && .venv-analysis/bin/pip install -r requirements-analysis.txt` also works.)

Run:

    UV_NO_CONFIG=1 harness/nanoagent/.venv/bin/python analysis/derive.py --tag main   # only step that reads logs/raw/
    .venv-analysis/bin/python analysis/make_plots.py --tag main                       # reads logs/jsonl/ only

`derive.py` runs in the harness venv because `counterfactual_submit.py` imports the plugins' verifiers.
`make_plots.py` writes `analysis/tables/<tag>.results.md` and `analysis/figs/<tag>_success_tokens.png`.
Without matplotlib it writes only the tables. The bootstrap intervals (section 8) use a fixed seed (580), so
reruns give identical numbers. The draft conclusion is `analysis/tables/main.conclusion_draft.md`, written
by hand from results.md. It is awaiting the user's review before it becomes the basis of the report.

## 2026-11-30: ablation (4 variants together, 528 runs)

- Before the start: repo at 0406936 (the user's commit of the main results) and harness at 8b4d0bb3, both trees clean.
  `git diff 1c4c803 HEAD -- scripts/` was empty (0 bytes), so the runner was identical to the main experiment's. The
  offline smoke test with all 4 variants passed 16/16. Balance $48.91 (shared course key). Estimate about $1.37.
- The user asked to run all 4 variants (baseline, recover_only, submit_only, cap_aware) together, interleaved in the same
  time window, so the 2x2 comparison uses only these runs. It is not pooled with the main 440. The main and ablation
  baselines are compared only as a consistency check.
- Command (tmux session "ablation"): run_matrix.py --models deepseek/deepseek-v4-flash-0731 openai/gpt-oss-120b --variants
  baseline recover_only submit_only cap_aware --trials 3 --tag ablation, with the same pins and backup as main.
- Ran 2026-11-30 15:23 to 22:21 UTC. 528/528 runs. DeepSeek all on Cohere, gpt-oss all on Crusoe. The runner flagged
  0 infrastructure failures. Cost $1.359, none missing. 5 runs hit the 180 s app timeout.
- Incident: in one run (6704045dc9774df59d9115bda8326bb5; DeepSeek, cap_aware, yi10_2/acl-small-k10, trial 3), attempt 1
  ended when the provider's stream dropped mid-reply ("APIError: Network connection lost."). Attempt 2 was then cut by the
  180 s run limit. That error text matched none of INFRA_MARKERS, so the runner counted the run as an ordinary failure.
  The rule set before the main experiment covers failures unrelated to the model's output, so by the rule as written this
  is an infrastructure failure: the marker list had missed it. Across all requests of task0, main and ablation it is the
  only call-level error other than the CancelledErrors that come from the 180 s timeout.
  - User decision: treat it as an infrastructure failure and re-run that run.
  - Changes:
    - scripts/run_matrix.py: added the marker "Network connection lost". On --resume, a finished run is now also treated
      as an infrastructure failure when one of its recorded calls fails under the current markers (infra_runs_from_calls),
      so that run is queued again.
    - analysis/derive.py: applies the same rule when it writes logs/jsonl/<tag>.runs.jsonl, setting infra_affected,
      counted_in_results=false and infra_reclassified. logs/raw/ is not edited.
  - Checks: the new rule selects exactly that one run in ablation, and none in main or task0. logs/jsonl/main.runs.jsonl
    is byte-identical after re-deriving. The offline smoke test passed 16/16 in all four --infra modes.
  - The re-run is made with --resume after the user commits these changes, so it records the new repo commit. The harness
    stays at 8b4d0bb3.
- analysis/make_plots.py is generalized to any set of variants and now has these sections:
  - section 9: successful and failed runs separately, with the token decomposition (for the conclusion);
  - section 10: the 2x2 with the interaction (ablation only);
  - section 11: consistency with the main experiment (ablation only).
  Sections 1-8 of main.results.md are unchanged, and section 9 is added there.

## 2026-11-30: ablation re-run, analysis, revised draft conclusion

- Re-run: with --resume on repo 2c45e4e (scripts/ differs from 0406936 only by the marker and the resume
  reclassification) and harness 8b4d0bb3. Exactly 1 cell was re-queued: run 4fde0e69, requeued_from 6704045d. It failed
  on its own (180 s timeout, no provider error) and counts. derive.py marks 6704045d as infra_reclassified. Result:
  528 counted runs, 1 infrastructure failure. That re-run is the only ablation run with a different repo commit.
- Tables: analysis/tables/ablation.results.md, with the 2x2 and interaction in section 10 and the consistency with
  main in section 11. Figure: analysis/figs/ablation_success_tokens.png. Section 12 (pairs that changed outcome, by
  cause) was added for both tags; sections 1-11 of main.results.md are unchanged.
- The baselines are consistent: main vs ablation success +1.5 pp [-7.3, +10.3] for DeepSeek and -6.1 pp [-14.2, +1.8]
  for gpt-oss (Fisher p 0.86 and 0.44). DeepSeek runs were about 6 s faster during the ablation window for both
  baseline and cap-aware.
- The draft conclusion (analysis/tables/main.conclusion_draft.md) was revised as the user asked:
  - The main claim stays baseline vs both flags, and the ablation is added as an analysis of which flag did what.
  - The gpt-oss efficiency gain is split between failed and successful runs.
  - The causes are attributed with the ablation.
  - Per-task results are marked as reference only.
  - Borderline intervals are hedged.
  - The wording is now "partly supported", with one sentence each on what was and was not supported.
  - (d) is stated as a structural limit.
  - Open point 1 is marked resolved.
- System python3 on this server is 3.6.8 and cannot run make_plots.py (it needs Python 3.8+). The tables-only command
  uses the harness venv's Python.
