# Draft conclusion, main experiment (for review, not yet the report)

Every number below is in `analysis/tables/main.results.md` (section in brackets), produced by
`analysis/make_plots.py --tag main` from `logs/jsonl/main.*.jsonl`. Differences are cap-aware minus
baseline. Intervals are 95% paired bootstrap intervals, resampling trials within each instance
(section 8). They cover trial-to-trial noise on this fixed set of 22 instances. The model-level rows
"instances resampled" also cover the choice of instances and are a little wider. Cap-aware here means
both flags on (`recover_truncation` and `submit_at_last_step`).

## Setting

- 440 runs: 22 instances x 2 models x 2 harnesses x 5 trials. Baseline and cap-aware runs of the same
  instance, model and trial ran back to back in random order. Providers were pinned (DeepSeek V4 Flash
  on Cohere, gpt-oss-120b on Crusoe).
- 0 infrastructure failures: 1 failed HTTP attempt out of 4,384, recovered by the backend retry
  [section 7]. All 440 runs count. 3 runs hit the app's 180 s run timeout (DeepSeek baseline 1,
  DeepSeek cap-aware 1, gpt-oss baseline 1) and count as failures.
- Cost $1.14, the sum of the per-request `usage.cost`.

## Draft conclusion (one paragraph, report style)

Truncation recovery removes the failure it targets: attempts that were cut off and ended without a
tool call went from 27 to 0 failed runs for DeepSeek V4 Flash and from 21 to 0 for gpt-oss-120b
[section 5]. That did not reliably raise the success rate, because many recovered attempts went on
to submit a wrong or empty answer. DeepSeek's success rate rose 6.4 points, from 73% to 79%, with
interval [-0.9, +13.6]. Paired runs split 7 baseline-only to 14 cap-aware-only (exact McNemar
p = 0.19), and tokens per success were flat at -3% [-16%, +13%]. gpt-oss's success rate was unchanged
at -1.8 points [-10.0, +6.4]. The clear effect is efficiency on gpt-oss: -40% tokens per success
[-53%, -23%], -14,764 tokens per run [-19,849, -9,838], -27 s per run [-33, -21] and -44 s per
success [-63, -27]. These come mainly from fewer outer-agent retries: 2.37 attempts per run for
baseline against 1.17 for cap-aware [section 5]. The change has a cost. On gpt-oss
canonicalize-concepts, success fell from 11/30 to 7/30, -13.3 points [-26.7, 0.0]. The submit-only
last step also produced invalid submissions that ended a run the baseline passed for the same
instance and trial: 5 times for DeepSeek and 2 for gpt-oss [section 6]. It also lowered the cached
share of input tokens, from 74% to 60% for DeepSeek and from 77% to 64% for gpt-oss [section 1]. The
controls (top-tfidf-terms) were unchanged in success and tokens, so the change adds no measurable
overhead where the baseline already succeeds in one attempt. In short, the hypothesis is half
supported. Cutting off planning and asking for one tool call works mechanically and makes gpt-oss
cheaper and faster at the same success rate. It does not, by itself, turn cut-off attempts into
correct answers.

## The numbers behind each claim

### Success rate (percentage points) [sections 1, 2, 8]

| model | baseline | cap-aware | difference [95% CI] | instances resampled | paired b / c, McNemar p |
|---|---|---|---|---|---|
| DeepSeek V4 Flash | 80/110 (73%) | 87/110 (79%) | +6.4 [-0.9, +13.6] | [-1.8, +13.6] | 7 / 14, p = 0.19 |
| gpt-oss-120b | 65/110 (59%) | 63/110 (57%) | -1.8 [-10.0, +6.4] | [-15.5, +10.0] | 16 / 14, p = 0.86 |

### Tokens and time, model level [sections 1, 8]

| model | tokens / run | tokens / success | tokens / success (%) | latency / run (s) | latency / success (s) |
|---|---|---|---|---|---|
| DeepSeek V4 Flash | +1,741 [-1,475, +5,062] | -1,065 [-7,203, +4,996] | -3% [-16%, +13%] | -4.6 [-10.5, +1.2] | -12.0 [-24.4, -0.1] |
| gpt-oss-120b | -14,764 [-19,849, -9,838] | -23,877 [-37,131, -12,012] | -40% [-53%, -23%] | -27.0 [-33.3, -20.9] | -44.0 [-62.5, -27.4] |

Cost per success: DeepSeek $0.0038 to $0.0039, gpt-oss $0.0049 to $0.0028 [section 1].

### Per task [section 8]

The intervals that exclude 0 are listed below. Everything else in the per-task rows has an interval
containing 0.

- DeepSeek
  - canonicalize-concepts: tokens / run -2,269 [-4,141, -589]; latency / run -9.6 s [-15.9, -4.0];
    latency / success -12.6 s [-25.2, -3.2].
  - find-frequent-pairs: success +10.0 points [0.0, +20.0], with the lower bound at 0; tokens / run
    +11,340 [+4,788, +18,197], so cap-aware used more tokens here.
- gpt-oss
  - tokens / run is lower in all four target tasks: canonicalize-concepts -14,815, find-concept-gaps
    -31,065, find-frequent-pairs -11,381, find-similar-pairs -16,175. Each interval excludes 0.
  - latency / run is likewise lower in all four target tasks.
  - canonicalize-concepts: success -13.3 points [-26.7, 0.0], with the upper bound at 0.
  - find-concept-gaps: tokens / success -47% [-72%, -2%].
- Control (top-tfidf-terms): success 100% in both harnesses for both models. Tokens / run +22
  [-41, +90] for DeepSeek and -359 [-1,800, +783] for gpt-oss.

### Failure classes [section 5]

| model, harness | failed runs | (a) cut off, no tool call | (d) cut off in submit-only step | (b) last step, no submit | (c) other |
|---|---|---|---|---|---|
| DeepSeek baseline | 30 | 27 | 0 | 0 | 3 |
| DeepSeek cap-aware | 23 | 0 | 9 | 0 | 14 |
| gpt-oss baseline | 45 | 21 | 0 | 15 | 9 |
| gpt-oss cap-aware | 47 | 0 | 2 | 5 | 40 |

### Submit-only last step [section 6]

| model | submitted there | valid | empty | invalid, ended the run | ... baseline passed the same instance and trial |
|---|---|---|---|---|---|
| DeepSeek | 40 | 22 | 14 | 14 | 5 |
| gpt-oss | 25 | 15 | 12 | 10 | 2 |

## Open points for the report

1. The ablation (`recover_only` and `submit_only`, 3 trials) is meant to separate the two flags. In
   particular, it should show whether the (d) failures and the 7 candidate harms come from the
   submit-only step, and whether the gpt-oss savings come from recovery alone. Those runs happen
   after the main experiment. Their comparison with the main baseline is therefore not interleaved
   in time, and the report has to say so.
2. Recovered gpt-oss attempts on canonicalize-concepts submit wrong answers more often. The report
   should show one or two concrete transcripts (from `logs/raw`, archived) rather than guess why.
3. The intervals are conditional on the 22 instances. With 4 to 6 instances per task, the per-task
   intervals say nothing about other instances of the same task.
