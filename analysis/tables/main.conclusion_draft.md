# Draft conclusion, main experiment plus ablation (for review, not yet the report)

The main claim is the main experiment's comparison, fixed before it ran: baseline vs cap-aware with both flags on
(`recover_truncation` and `submit_at_last_step`). The ablation does not replace that comparison. It is used only to
analyse which of the two flags produced each effect.

Sources:
- Main experiment: `analysis/tables/main.results.md`, made from `logs/jsonl/main.*.jsonl`. Section numbers in brackets
  refer to it.
- Ablation: `analysis/tables/ablation.results.md` ("A§"), made from `logs/jsonl/ablation.*.jsonl`. Its 528 counted runs
  are never pooled with the main 440.

Intervals:
- All intervals are 95% paired bootstrap intervals that resample trials within each instance. They cover trial-to-trial
  noise on this fixed set of 22 instances.
- The rows "instances resampled" also cover the choice of instances, and are wider.
- Strong claims are made only at the model level. Per-task results are for reference.

## Setting

- **Main experiment.** 440 runs: 22 instances x 2 models x 2 harnesses x 5 trials.
  - The baseline and cap-aware runs of each (instance, model, trial) ran back to back, in random order.
  - Providers were pinned: DeepSeek V4 Flash on Cohere, gpt-oss-120b on Crusoe.
  - 0 infrastructure failures (1 failed HTTP attempt out of 4,384, recovered by the backend retry) [section 7].
  - 3 runs hit the app's 180 s run timeout and count as failures.
  - Cost $1.14.
- **Ablation.** 528 counted runs: the four variants (baseline, recover-only, submit-only, cap-aware) x 2 models x 3
  trials, interleaved in the same time window.
  - Same providers, same infrastructure rule, harness 8b4d0bb3.
  - 1 run was re-classified as an infrastructure failure and re-run. A mid-stream "Network connection lost" was missing
    from the marker list (NOTES.md). The re-run failed on its own and is counted.
  - Cost $1.37.

## Draft conclusion (one paragraph, report style)

The hypothesis is partly supported.

- **Supported:** truncation recovery removes the failure it targets. Attempts that were cut off and ended without a
  tool call fell from 27 to 0 failed runs for DeepSeek V4 Flash, and from 21 to 0 for gpt-oss-120b [section 5]. With
  both flags on, gpt-oss reaches the same success rate with much less work: -40% tokens per success [-53%, -23%] and
  -44 s per success [-63, -27].
- **Not supported:** the success rate did not rise on either model. DeepSeek +6.4 points [-0.9, +13.6] (paired 7
  baseline-only vs 14 cap-aware-only, exact McNemar p = 0.19). gpt-oss -1.8 points [-10.0, +6.4]. Many recovered
  attempts go on to submit a wrong or empty answer.

Most of gpt-oss's saving comes from failed runs that end sooner, not from successes that get cheaper. Of the -14,764
tokens per run [-19,849, -9,838], -12,232 [-18,201, -6,525], about 83%, comes from failed runs; -2,532 [-6,133,
+1,084] comes from successful runs [section 9].

The ablation shows that both flags cut gpt-oss's re-calls and tokens, and that their effects roughly add up. The
submit-only last step gives the larger share of the token saving. It also brings a structural limit: on tasks with
long answers, the forced submission itself hits the 2,048-token reply cap. The controls (top-tfidf-terms) are
unchanged in success and tokens, so the change adds no measurable overhead where the baseline already succeeds in one
attempt.

## 1. Main experiment, model level (the claims)

### Success rate (percentage points) [sections 1, 2, 8]

| model | baseline | cap-aware | difference [95% CI] | instances resampled | paired b / c, McNemar p |
|---|---|---|---|---|---|
| DeepSeek V4 Flash | 80/110 (73%) | 87/110 (79%) | +6.4 [-0.9, +13.6] | [-1.8, +13.6] | 7 / 14, p = 0.19 |
| gpt-oss-120b | 65/110 (59%) | 63/110 (57%) | -1.8 [-10.0, +6.4] | [-15.5, +10.0] | 16 / 14, p = 0.86 |

### Tokens and time [sections 1, 8]

| model | tokens / run | tokens / success | tokens / success (%) | latency / run (s) | latency / success (s) |
|---|---|---|---|---|---|
| DeepSeek V4 Flash | +1,741 [-1,475, +5,062] | -1,065 [-7,203, +4,996] | -3% [-16%, +13%] | -4.6 [-10.5, +1.2] | -12.0 [-24.4, -0.1] |
| gpt-oss-120b | -14,764 [-19,849, -9,838] | -23,877 [-37,131, -12,012] | -40% [-53%, -23%] | -27.0 [-33.3, -20.9] | -44.0 [-62.5, -27.4] |

- DeepSeek's latency per success may be lower: the upper end of its interval is -0.1 s, practically 0, and with whole
  instances resampled the interval is [-29.6, +0.5].
- Cost per success: DeepSeek $0.0038 to $0.0039; gpt-oss $0.0049 to $0.0028 [section 1].
- Cached share of input tokens fell from 74% to 60% (DeepSeek) and from 77% to 64% (gpt-oss) [section 1]. The
  submit-only last step changes the tool list on that request, which breaks the prompt cache.

### Where gpt-oss's saving comes from [section 9]

| | baseline | cap-aware | difference [95% CI] |
|---|---|---|---|
| successful runs | 65, 21,978 tokens each, 1.45 attempts | 63, 18,254 tokens each, 1.16 attempts | share of tokens / run: -2,532 [-6,133, +1,084] |
| failed runs | 45, 54,762 tokens each, 3.71 attempts | 47, 23,804 tokens each, 1.19 attempts | share of tokens / run: -12,232 [-18,201, -6,525]; tokens / failed run: -30,959 [-41,030, -21,006] |
| attempts / run | 2.37 | 1.17 | -1.20 [-1.44, -0.97] |

- Cap-aware failed runs end after about one attempt. Baseline failed runs are re-called about 3.7 times by the outer
  agent and still fail.
- One part of this is runs that ended on an invalid forced submission at the last step (later_attempts_in_run = 0).
  There were 10 such runs, at 29,153 tokens each on average. Their paired baseline runs (same instance and trial):
  - failed in 8 of 10 cases;
  - used 2.30 attempts each on average.
  So in most of these runs the forced submit cut short re-calls that would not have succeeded. In 2 runs it ended a run
  that the baseline passed (section 4 below).
- The reduction in re-calls therefore is mostly "failures that end sooner". It does not mean the change succeeds more
  often on the first attempt.

## 2. Ablation: which flag does what (analysis, not a new main claim)

### 2 x 2, model level (A§10)

Differences are from baseline, all in the ablation's own runs (66 paired units per model). The interaction is
(cap-aware minus submit-only) minus (recover-only minus baseline); 0 means the two effects add up.

| model | effect | success (pp) | tokens / run | tokens / success | latency / run (s) | latency / success (s) |
|---|---|---|---|---|---|---|
| DeepSeek | recover only | +3.0 [-6.1, +13.6] | -3,414 [-6,002, -790] | -5,978 [-11,663, -777] (-15%) | -6.9 [-11.1, -2.9] | -11.6 [-22.0, -2.4] |
| DeepSeek | submit only | -6.1 [-15.2, +3.0] | +600 [-2,821, +3,941] | +4,416 [-2,681, +11,863] (+11%) | +0.5 [-5.3, +6.3] | +6.7 [-6.7, +20.4] |
| DeepSeek | both | +4.5 [-1.5, +10.6] | -938 [-3,627, +1,697] | -3,486 [-7,564, +71] (-9%) | -4.5 [-10.0, +0.7] | -9.5 [-18.1, -2.2] |
| DeepSeek | interaction | +7.6 [-6.1, +19.7] | +1,876 [-1,434, +5,156] | -1,924 [-10,732, +7,303] | +1.9 [-3.3, +7.0] | -4.6 [-19.8, +11.5] |
| gpt-oss | recover only | +3.0 [-7.6, +13.6] | -5,668 [-11,616, -76] | -14,161 [-35,308, +4,505] (-19%) | -16.5 [-25.2, -8.2] | -36.0 [-68.2, -7.5] |
| gpt-oss | submit only | +1.5 [-6.1, +9.1] | -13,527 [-19,372, -7,802] | -26,881 [-44,981, -11,043] (-36%) | -17.9 [-25.3, -10.5] | -36.2 [-61.8, -13.1] |
| gpt-oss | both | +1.5 [-6.1, +9.1] | -18,788 [-24,075, -13,782] | -36,526 [-53,168, -22,744] (-49%) | -32.4 [-39.1, -25.8] | -62.7 [-87.3, -42.6] |
| gpt-oss | interaction | -3.0 [-18.2, +12.1] | +407 [-6,855, +7,655] | +4,516 [-18,858, +29,659] | +2.0 [-8.3, +12.5] | +9.5 [-25.6, +47.0] |

- No success-rate effect excludes 0, for either flag or for both.
- DeepSeek submit-only alone may lower success: -6.1 points [-15.2, +3.0], and [-13.6, 0.0] with whole instances
  resampled. Paired runs are 8 baseline-only vs 4 submit-only-only (McNemar p = 0.39). This is a possible harm, not an
  established one. Recovery may offset it: the interaction is +7.6 [-6.1, +19.7] and is itself not distinguishable
  from 0.
- The both-flags rows reproduce the main experiment in direction and size:
  - DeepSeek success +4.5 here vs +6.4 in main;
  - gpt-oss tokens / success -49% here vs -40% in main.

### Consistency of the two experiments' baselines (A§11)

| model | main baseline | ablation baseline | difference [95% CI] | Fisher p |
|---|---|---|---|---|
| DeepSeek | 80/110 (73%) | 49/66 (74%) | +1.5 [-7.3, +10.3] | 0.86 |
| gpt-oss | 65/110 (59%); 54.5% in trials 1-3 | 35/66 (53%) | -6.1 [-14.2, +1.8] | 0.44 |

- The baselines agree within noise.
- Tokens per run agree:
  - DeepSeek +3 [-2,725, +2,717];
  - gpt-oss +4,351 [-2,672, +11,258].
- DeepSeek ran faster during the ablation's time window, by -6.1 s per run [-11.8, -0.4] for baseline and -5.9 s for
  cap-aware. This is a time-of-day effect on latency that both variants share. It is why the 2x2 uses only runs from
  the same time window.

## 3. The three questions from the main experiment, answered by the ablation

### (i) gpt-oss's fewer re-calls and lower cost come from both flags, more from the submit-only step

| | attempts / run vs baseline | tokens / run | of which from failed runs |
|---|---|---|---|
| recover only | -0.88 [-1.17, -0.61] | -5,668 [-11,616, -76] | -3,628 [-11,236, +3,471] |
| submit only | -0.73 [-0.98, -0.47] | -13,527 [-19,372, -7,802] | -8,456 [-15,101, -1,944] |
| both | -1.42 [-1.68, -1.17] | -18,788 [-24,075, -13,782] | -13,428 [-19,757, -7,595] |

Source: A§9.

- **Each flag alone reduces re-calls.** Recovery keeps a cut-off attempt alive inside the task agent instead of handing
  it back to the outer agent. The submit-only step makes the attempt end with a submission.
- **The submit-only step gives the larger token saving**, and it does so in both successful and failed runs:
  - failed run mean: -16,774 [-27,759, -5,762];
  - successful runs' share: -5,071 [-8,619, -1,596].
- Of the submit-only runs that ended on an invalid forced submission (13, A§9), the paired baseline failed in 10, after
  3.62 attempts on average. So again the saving is mostly failures that end sooner.
- **The two savings add up:** the interaction on tokens per run is +407 [-6,855, +7,655].
- **On DeepSeek, only recovery saves tokens:** -3,414 per run [-6,002, -790]. The submit-only step does not:
  +600 [-2,821, +3,941].

### (ii) (d) failures come from the submit-only step, and recovery makes them more frequent

- (d) can only happen in variants with the submit-only step. Failed runs of class (d) (A§5):

  | model | submit-only | cap-aware |
  |---|---|---|
  | DeepSeek | 1 | 8 |
  | gpt-oss | 1 | 2 |

- Recovery keeps more attempts alive until the last step (A§6). Attempts reaching the last step went from 23 to 44
  (DeepSeek) and from 33 to 46 (gpt-oss).
- With submit-only alone, DeepSeek's cut-offs still end attempts early: 18 failed runs of class (a).
- **This is a structural limit of the change, not noise.** The forced submission is itself a model reply, so it falls
  under the same 2,048-token cap, reasoning included. On tasks whose answer is long (many pairs, e.g. yi10_2 acl-full
  and acl-small), the model can be cut off while writing the submission. In the main experiment, 18 DeepSeek attempts
  and 2 gpt-oss attempts were cut off this way, ending 9 DeepSeek and 2 gpt-oss runs [sections 5, 6]. Neither flag can
  fix this. Fixing it would need the answer to bypass the model's reply, e.g. the `submit_from_file` fallback in
  CLAUDE.md.

### (iii) Runs the baseline passed and the variant failed come from both flags, at about the level of trial noise

Pairs where the baseline passed and the variant failed ("lost"), by why the variant failed, and the reverse ("won") (A§12):

| model | variant | lost | invalid forced submit (submit step) | recovered, then invalid (recovery) | other | won (reverse direction) |
|---|---|---|---|---|---|---|
| DeepSeek | recover only | 6 | - | 4 | 2 | 8 |
| DeepSeek | submit only | 8 | 4 | - | 4 (cut off, class a) | 4 |
| DeepSeek | cap-aware | 2 | 2 | 0 | 0 | 5 |
| gpt-oss | recover only | 9 | - | 3 | 6 (5 class b, 1 class a) | 11 |
| gpt-oss | submit only | 6 | 3 | - | 3 | 7 |
| gpt-oss | cap-aware | 8 | 4 | 3 | 1 | 9 |

- **Both flags produce losses of their own kind:**
  - the submit-only step: invalid forced submissions, 2 to 4 per variant and model;
  - recovery: wrong answers after a recovery, 3 to 4.
- **Neither flag shows more losses than wins.**
- **Some "losses" are not caused by the flag at all.** For example, the 4 DeepSeek submit-only losses of class (a) are
  cut-offs that the submit-only flag does not touch. That puts trial noise at about 4 to 6 discordant pairs per
  comparison.
- **In the main experiment, losses split the same way [section 12]:**
  - DeepSeek: 5 of 7 were invalid forced submissions;
  - gpt-oss: 8 of 16 were wrong answers after recovery, 2 were invalid forced submissions.

## 4. Per task (for reference only)

The main experiment's section 8 has 60 per-task intervals (5 tasks x 2 models x 6 metrics), and the ablation has three
times as many. Some will exclude 0 by chance, so none of the following is a claim [section 8].

- **gpt-oss, all four target tasks:** tokens per run and latency per run are lower. For each task and both metrics, the
  interval excludes 0. This matches the model-level result.
- **gpt-oss canonicalize-concepts:** success may be lower, 11/30 to 7/30, -13.3 points [-26.7, 0.0] (the upper bound
  is exactly 0). In the ablation it is 28% baseline vs 39% cap-aware (A§3), so the main-experiment drop did not
  replicate.
- **DeepSeek find-frequent-pairs:** success may be higher, +10.0 points [0.0, +20.0] (the lower bound is exactly 0). In
  the ablation every variant scored 50%.
- **Control (top-tfidf-terms):**
  - success 100% in every variant, for both models, in both experiments;
  - tokens per run in the main experiment: DeepSeek +22 [-41, +90], gpt-oss -359 [-1,800, +783].

## Open points for the report

1. Resolved by the ablation: the two flags were compared against a baseline run in the same time window (section 2).
   The main baseline and the ablation baseline agree within noise.
2. Recovered gpt-oss attempts that submit wrong answers, and the empty `{"pairs": []}` forced submissions (12 of 25 in
   main, section 6). The report should show one or two transcripts from `logs/raw` (archived), rather than guess why.
3. The intervals are conditional on the 22 instances. With 4 to 6 instances per task, the per-task intervals say
   nothing about other instances of the same task.
