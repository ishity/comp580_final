# CLAUDE.md: COMP 580 Final Project (Agentic Harness Efficiency)

This file tells Claude how to run this project end to end. Read it fully before doing anything.

## 1. What this project is

COMP 580 (Rice University) final project. We modify an LLM agent **harness** (NanoAgent, run inside the Rush Lab app's terminal) so that the **same LLM** solves the **same verifiable tasks** with fewer tokens, lower latency, or higher success. We prove it with a fair baseline comparison and write a report.

- The **harness** is the thing we change. The **plugins** (tasks + validators) are the evaluation set. Do not "improve" plugins to make results look better.
- Final report (PDF via Canvas) due **December 15, 11:59 p.m. CT**. It must list the NetIDs of all team members.
- Code is submitted as a fork of the harness repository plus a Pull Request to the NanoAgent (or relevant harness) repository.

### Team

| Name | NetID | Milestone plugins |
|---|---|---|
| Yuri Ishitoya | yi10 | see below |
| Yin Min Thant | yt52 | see below |

Yuri's plugins (GapMap pipeline over an ACL Anthology corpus; tools exchange run ids and rank ranges so long lists never pass through the model; most tasks have a budget and a hidden reference tool):

1. https://github.com/ishity/COMP580_yi10_1 (find-similar-pairs, SimHash LSH under a scoring budget)
2. https://github.com/ishity/COMP580_yi10_2 (find-frequent-pairs, Count-Min Sketch under memory and query budgets)
3. https://github.com/ishity/COMP580_yi10_3 (find-concept-gaps, MinHash under one cost budget)
4. https://github.com/ishity/COMP580_yi10_4 (find-emerged-gaps, two-stage temporal backtest, no budget)
5. https://github.com/ishity/COMP580_yi10_5 (top-tfidf-terms, TF-IDF with the right df scope)

Data generators: https://github.com/ishity/COMP580_yi10_datagen

Teammate plugins (all GapMap-themed, data bundled as JSON under `src/plugin/data/<dataset>/`, datasets `small`, `standard`, `edge-cases`):

1. https://github.com/rachelyin17/gapmap-concept-normalize
2. https://github.com/rachelyin17/gapmap-concept-clusters
3. https://github.com/rachelyin17/gapmap-venn-regions
4. https://github.com/rachelyin17/gapmap-benchmark-report
5. https://github.com/rachelyin17/gapmap-rater-agreement

TODO: add any other team members and their plugins.

## 2. Working hypothesis

Both milestone reports hit the same failure on RUSH Lab with DeepSeek V4 Flash 0731: the hosted model's reply is capped near 2,048 tokens **including reasoning**, and on larger instances the model plans in its reasoning, gets cut off, and the attempt ends without a tool call or a submission.

Evidence:
- Yuri's plugins: 3 of 20 instances never completed (plugin 2 acl-full, plugin 3 acl-small x2), every attempt cut off. Cut-off attempts still spend the persistent per-instance budget, so retries in the same workspace start weaker (plugin 2 acl-small k=10 ended invalid this way). The agent also tends to stop with budget left (plugin 1 nlp-small: 500 of 2,000 unused, recall 0.762; plugin 3 acl-full: 5,260 unused, 20/23).
- Teammate's plugins: concept-normalize failed on a 58-keyword dataset (cut off before submitting) and 3 of 3 attempts on a 39-keyword dataset; datasets were shrunk to fit the cap.
- Yuri's plugins already keep long lists out of the model, yet still fail, so the main waste is **unbounded planning before acting**, not typing long answers.

Planned modification (behind a CLI flag, e.g. `--cap-aware`, default off), a general change to the agent loop:
1. **Truncation recovery.** When a model reply ends because of the length cap (e.g. `finish_reason == "length"`) without a tool call, do not end the attempt. Keep at most a short tail of the partial reasoning, and send a fixed message telling the model it was cut off and to make the next single tool call now rather than plan everything.
2. **Premature-stop check.** When the model tries to end without having called the task's submission tool, send one fixed reminder that the task is not submitted. Do not reveal any budget, answer or hint that the plugin itself did not already return.

Both messages are fixed strings, identical for every task, and documented verbatim in the report.

Expected effect: higher success rate on instances the baseline never completes; fewer total tokens and less wall time per successful task, because cut-off attempts no longer restart from scratch; no change on instances the baseline already solves in one attempt.

Fallback idea if Phase 1 shows the teammate's tasks fail mainly from typing long answers: a `submit_from_file(path)` tool so answers computed by a script are forwarded without passing through the model's output.

This hypothesis is provisional. **Phase 1 data decides.** If Task 0 shows the waste is elsewhere (e.g. repeated file reads, huge tool outputs, long system prompts), stop and report that to the user with numbers and a revised hypothesis before implementing anything.

## 3. Phases and checkpoints

Work in this order. At each **CHECKPOINT**, stop, summarize findings with numbers, and wait for the user's go-ahead.

### Phase 0: Reconnaissance (no code changes)
1. Identify exactly which NanoAgent the Rush Lab app uses (repo URL, version, language). Several projects share the name (e.g. ASSERT-KTH/nano-agent in Python, nano-harness/nano-agent in Go). Do not guess.
2. Read the harness: agent loop, tool registration, how a plugin's tools (including the submission tool and hidden `pin_*` tools) are exposed, where token counts and latency are recorded, how models are selected.
3. Find where the harness receives each model reply and whether it can see that a reply was cut off by the length cap (e.g. `finish_reason`). Find out what currently happens after a cut-off: does NanoAgent end the attempt, and does RUSH Lab's outer agent retry by itself (Yuri's report says it often does)? This decides whether the planned modification is feasible and what the true baseline behavior is.
4. List the models available in Rush Lab and their settings (temperature, seed, output caps).
5. Clone all candidate plugins, run their test suites, confirm they pass.

**CHECKPOINT A:** report harness structure, feasibility of the modification, available models.

### Phase 1: Task 0 (baseline exploration, required by the report)
1. Choose 5 tasks: about 3 to 4 where the baseline is known to get cut off, plus 1 to 2 controls the baseline already solves (to show the change does not hurt or add overhead). Suggested: COMP580_yi10_1 (LSH), COMP580_yi10_2 (Count-Min Sketch), COMP580_yi10_3 (MinHash gaps), gapmap-concept-normalize (with a larger dataset), and COMP580_yi10_5 (TF-IDF) or gapmap-concept-clusters as the control. Confirm the choice with the user.
2. Budget plugins keep ledgers in the workspace across sessions. Before every run, reset the ledgers (or use a fresh workspace) so each trial starts from the same state. Never let a previous trial's spent budget leak into the next.
3. Run each task with the unmodified harness on every available model (at least 2), all instances.
4. Record per run: model, cached tokens, input tokens, output tokens, success/failure, failure location and reason, latency, number of turns, number of cut-off replies, tokens spent in cut-off replies, budget left unused, verifier score and message.
5. Break down where tokens go (system prompt, tool schemas, tool outputs, model reasoning, final answer).

**CHECKPOINT B:** present per-task, per-model tables and the token breakdown. Confirm or revise the hypothesis.

### Phase 2: Dataset size axis
1. For each selected plugin, add one or two larger datasets that exceed the baseline's output budget, generated by a deterministic script with a fixed seed.
2. Large datasets must pass the plugin's existing validator, oracle, and test suite unchanged. Do not modify `rules.py`, verifier logic, or oracle code. If a size limit test blocks a new dataset, report it to the user rather than editing the test.
3. Keep each plugin's additions separate so the user can commit them per plugin. Do not commit them yourself.

### Phase 3: Implement the harness modification
1. Fork the harness repo; work on a feature branch.
2. Implement the change behind a flag, default off, so the baseline is byte-for-byte the original behavior.
3. Any prompt text added for the modification is only active when the flag is on. Document it verbatim in the report.
4. Add unit tests for the new tool and the flag.

### Phase 4: Experiments
Fairness rules (non-negotiable):
- Same model and version, same task inputs, same temperature/seed/settings for baseline and modified runs.
- Compare harnesses within each model, never across models.
- At least 3 trials per (task, dataset, model, harness) cell. Run more if variance is high.
- Interleave baseline and modified runs in time (not all baseline first) so API load affects both equally. Log timestamps and any HTTP errors.
- Never drop failed runs. Failures count.

Primary metrics: (1) task success rate (verifier valid), (2) total tokens per task including cut-off attempts, (3) end-to-end latency. Also report verifier score (recall), number of cut-off replies, and tokens lost to them. Also report input, cached and total tokens and turn count, because the modification may add turns and input tokens; do not hide that.

### Phase 5: Analysis and plots
1. Write `analysis/make_plots.py` that regenerates every table and figure from the raw logs with one command. Main plot: success rate and total tokens per task, baseline vs modified, per task and model.
2. Report mean and spread (std or min/max) across trials.

**CHECKPOINT C:** present results and the draft conclusion before writing the report.

### Phase 6: Report and PR
1. Draft the report following the required section order (see section 5).
2. Prepare the PR description (what changed, how to enable it, evaluation summary).
3. Write the PR description to `report/PR_DESCRIPTION.md`. Do not push, open the PR, or submit anything; the user does that.

## 4. Repository layout (this project's working repo)

```
comp580-final/
  CLAUDE.md
  harness/            # fork of NanoAgent (git submodule or clone)
  plugins/            # clones of the 5 selected plugins
  scripts/
    run_matrix.py     # runs (task x dataset x model x harness x trial), writes logs
    gen_large_data.py # deterministic large datasets
  logs/raw/           # one JSONL line per run, never edited by hand
  analysis/
    make_plots.py
    tables/  figs/
  report/
```

Raw log schema (one JSON object per run):
`run_id, timestamp_utc, task, dataset, model, harness_variant, trial, input_tokens, cached_tokens, output_tokens, turns, latency_s, valid, score, verifier_message, failure_stage, failure_reason, http_errors`

## 5. Report outline (required by the assignment)

0. Task 0 tables, per task and model (all fields from Phase 1).
1. Task selection (1 to 2 paragraphs).
2. Task validation: how each validator verifies without an LLM, why it catches corner cases, how it was developed and checked, prompts used.
3. Idea and hypothesis (1 to 2 paragraphs, concrete mechanism).
4. Dataset design and variation; why results are not an artifact.
5. Baseline and fair comparisons, with links to the baseline code and numerical baseline results.
6. Harness modifications, concretely (files, flag, behavior).
7. Evaluation metrics (2 to 3 primary), stability across trials, other sources of variation.
8. Experimental results (1 to 2 paragraphs per use case).
9. Conclusion (1 paragraph).

Writing style: plain, specific, numbers over adjectives. No em-dashes.

## 6. Rules

- **Never run `git commit` or `git push` (including `--amend`, tags, and pushes to forks). Never open a PR. The user does all commits and pushes.** Leave changes in the working tree and, when a unit of work is done, tell the user which files changed and suggest a commit message.

- Never hardcode answers, special-case task inputs, or read the hidden expected answer in the harness. The improvement must be general.
- Never edit validators, oracles, or rules to change scores.
- Never put API keys or `.env` files in tracked files. Read keys from environment variables.
- Ask before: installing anything outside the project, spending large API budgets (estimate cost before the full matrix), or deleting logs.
- If something in this file conflicts with what you observe in the code, trust the code, stop, and tell the user.
- Keep a short progress log in `NOTES.md` (date, what was done, open questions).
