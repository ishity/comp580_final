# Task 0 baseline summary (task0)

132 runs, 232 inner attempts, 1280 model requests; trials [1, 2, 3].
Cut-off = completion tokens >= 2048 or finish_reason length (recomputed from calls.jsonl).
Success = some attempt passed the verifier on the instance's own inputs. Runs that passed only on inputs the outer agent changed: yi10_1/nlp-large-0.80 gpt-oss-120b trial 2.

## 1. Per task and model (mean ± std across trials; each trial's value is over that task's instances)

| task | model | valid | success rate | tokens/run | latency/run | cut replies/run | share of tokens in cut attempts | attempts/run |
|---|---|---|---|---|---|---|---|---|
| normalize | DeepSeek V4 Flash | 16/18 | 0.89 ± 0.10 | 11203 ± 316 | 15s ± 2s | 0.1 ± 0.2 | 6% ± 10% | 1.1 ± 0.1 |
| normalize | gpt-oss-120b | 7/18 | 0.39 ± 0.19 | 18477 ± 5325 | 56s ± 12s | 2.0 ± 0.8 | 69% ± 19% | 2.4 ± 0.5 |
| yi10_1 | DeepSeek V4 Flash | 9/12 | 0.75 ± 0.00 | 40516 ± 2287 | 49s ± 5s | 0.8 ± 0.1 | 36% ± 8% | 1.7 ± 0.1 |
| yi10_1 | gpt-oss-120b | 6/12 | 0.50 ± 0.25 | 35979 ± 10974 | 49s ± 5s | 0.2 ± 0.2 | 14% ± 19% | 2.3 ± 0.8 |
| yi10_2 | DeepSeek V4 Flash | 6/12 | 0.50 ± 0.00 | 33192 ± 1777 | 54s ± 10s | 1.7 ± 0.3 | 66% ± 2% | 2.1 ± 0.1 |
| yi10_2 | gpt-oss-120b | 7/12 | 0.58 ± 0.14 | 23990 ± 2635 | 38s ± 1s | 0.3 ± 0.4 | 30% ± 26% | 1.8 ± 0.7 |
| yi10_3 | DeepSeek V4 Flash | 6/12 | 0.50 ± 0.25 | 45348 ± 22089 | 59s ± 26s | 1.7 ± 0.9 | 64% ± 36% | 1.8 ± 0.6 |
| yi10_3 | gpt-oss-120b | 5/12 | 0.42 ± 0.14 | 46148 ± 9629 | 64s ± 21s | 0.2 ± 0.2 | 16% ± 15% | 2.4 ± 0.8 |
| yi10_5 | DeepSeek V4 Flash | 12/12 | 1.00 ± 0.00 | 9889 ± 87 | 13s ± 0s | 0.0 ± 0.0 | 0% ± 0% | 1.0 ± 0.0 |
| yi10_5 | gpt-oss-120b | 12/12 | 1.00 ± 0.00 | 7073 ± 82 | 13s ± 0s | 0.0 ± 0.0 | 0% ± 0% | 1.0 ± 0.0 |

## 2. Per instance and model (mean (min-max) over trials)

| instance | model | valid by trial | tokens | latency s | attempts | cut replies | of them in tool call | tokens in cut attempts | scores | budget used (final ledger) | fail cause |
|---|---|---|---|---|---|---|---|---|---|---|---|
| normalize/edge-cases-false | DeepSeek V4 Flash | YYY | 10820 (10492-10990) | 15 (13-16) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | -; -; - | -,-,- |
| normalize/edge-cases-false | gpt-oss-120b | YYn | 23452 (10899-45333) | 71 (20-163) | 2.3 (1.0-5.0) | 6 | 2 | 14028 (0-29420) | 1.000/1.000/0.000 | -; -; - | -,-,c |
| normalize/edge-cases-true | DeepSeek V4 Flash | nYn | 12594 (11422-14598) | 23 (14-35) | 1.3 (1.0-2.0) | 2 | 0 | 3873 (0-11618) | 1.000/0.750 | -; -; - | a,-,c |
| normalize/edge-cases-true | gpt-oss-120b | nnn | 8175 (7145-8706) | 21 (18-23) | 1.7 (1.0-2.0) | 3 | 0 | 6093 (6075-6126) | - | -; -; - | a,a,a |
| normalize/small-false | DeepSeek V4 Flash | YYY | 10266 (10233-10309) | 12 (12-13) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | -; -; - | -,-,- |
| normalize/small-false | gpt-oss-120b | YYn | 13881 (11576-18043) | 54 (34-72) | 2.0 (1.0-3.0) | 3 | 1 | 5492 (0-10077) | 1.000/1.000 | -; -; - | -,-,a |
| normalize/small-true | DeepSeek V4 Flash | YYY | 11182 (11068-11258) | 13 (12-14) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | -; -; - | -,-,- |
| normalize/small-true | gpt-oss-120b | nnn | 33675 (29475-35894) | 98 (78-121) | 4.7 (4.0-5.0) | 14 | 0 | 28746 (24772-30823) | - | -; -; - | a,a,a |
| normalize/standard-false | DeepSeek V4 Flash | YYY | 10664 (10534-10886) | 13 (12-13) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | -; -; - | -,-,- |
| normalize/standard-false | gpt-oss-120b | YYY | 19925 (11939-23992) | 60 (33-105) | 1.0 (1.0-1.0) | 6 | 6 | 14862 (0-22379) | 1.000/1.000/1.000 | -; -; - | -,-,- |
| normalize/standard-true | DeepSeek V4 Flash | YYY | 11690 (11576-11835) | 16 (15-17) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | -; -; - | -,-,- |
| normalize/standard-true | gpt-oss-120b | nnn | 11757 (8803-16007) | 29 (21-34) | 2.7 (2.0-3.0) | 4 | 0 | 8345 (6201-12562) | - | -; -; - | a,a,a |
| yi10_1/edge-cases-0.90 | DeepSeek V4 Flash | YYY | 31132 (25577-40072) | 24 (21-29) | 1.0 (1.0-1.0) | 1 | 1 | 12624 (0-37873) | 1.000/1.000/1.000 | 186/190; 186/190; 186/190 | -,-,- |
| yi10_1/edge-cases-0.90 | gpt-oss-120b | nYY | 56356 (22326-82563) | 56 (35-86) | 3.0 (1.0-5.0) | 1 | 0 | 6919 (0-20757) | 1.000/1.000 | 186/190; 186/190; 186/190 | b,-,- |
| yi10_1/nlp-large-0.80 | DeepSeek V4 Flash | nnn | 51462 (49045-53176) | 79 (67-86) | 2.7 (2.0-3.0) | 7 | 0 | 39662 (27082-46453) | - | 1235/3000; 3000/3000; 3000/3000 | a,a,a |
| yi10_1/nlp-large-0.80 | gpt-oss-120b | nnn | 39064 (30413-52271) | 66 (53-79) | 3.0 (3.0-3.0) | 2 | 0 | 8934 (0-16093) | 0.431/0.980/0.020 | 3000/3000; 3000/3000; 3000/3000 | a,a,c |
| yi10_1/nlp-small-0.80 | DeepSeek V4 Flash | YYY | 47944 (32865-73214) | 57 (40-87) | 1.3 (1.0-2.0) | 0 | 0 | 0 (0-0) | 1.000/0.952/0.905 | 1489/2000; 1830/2000; 1886/2000 | -,-,- |
| yi10_1/nlp-small-0.80 | gpt-oss-120b | nYY | 36668 (13881-79204) | 53 (29-92) | 2.3 (1.0-5.0) | 0 | 0 | 0 (0-0) | 1.000/0.905 | 1916/2000; 2000/2000; 2000/2000 | b,-,- |
| yi10_1/nlp-small-0.90-empty | DeepSeek V4 Flash | YYY | 31527 (20916-50908) | 38 (22-66) | 1.7 (1.0-3.0) | 2 | 0 | 5926 (0-17778) | 1.000/1.000/1.000 | 500/500; 500/500; 500/500 | -,-,- |
| yi10_1/nlp-small-0.90-empty | gpt-oss-120b | YYn | 11828 (9436-15675) | 20 (18-21) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000 | 500/500; 500/500; 218/500 | -,-,c |
| yi10_2/acl-full-k55 | DeepSeek V4 Flash | nnn | 32527 (20552-43058) | 75 (52-99) | 2.7 (2.0-3.0) | 9 | 1 | 27267 (16503-36895) | - | mem 3000/3000, q 0/400; mem 3000/3000, q 0/400; mem 3000/3000, q 0/400 | a,a,a |
| yi10_2/acl-full-k55 | gpt-oss-120b | nnn | 47036 (19625-61858) | 57 (18-82) | 3.3 (1.0-5.0) | 3 | 1 | 13352 (0-40056) | 0.616 | mem 3000/3000, q 200/400; mem 3000/3000, q 400/400; mem 3000/3000, q 400/400 | b,c,a |
| yi10_2/acl-small-k10 | DeepSeek V4 Flash | nnn | 65637 (62678-69695) | 100 (80-120) | 3.3 (3.0-4.0) | 10 | 1 | 59079 (54537-64451) | 0.000 | mem 1000/1000, q 500/500; mem 1000/1000, q 500/500; mem 1000/1000, q 0/500 | a,a,a |
| yi10_2/acl-small-k10 | gpt-oss-120b | nYn | 30052 (21106-45163) | 66 (47-96) | 2.0 (1.0-3.0) | 1 | 1 | 14049 (0-42148) | 0.920 | mem 1000/1000, q 500/500; mem 1000/1000, q 500/500; mem 992/1000, q 500/500 | c,-,b |
| yi10_2/acl-small-k100-empty | DeepSeek V4 Flash | YYY | 19871 (16972-25641) | 24 (17-34) | 1.3 (1.0-2.0) | 1 | 0 | 1922 (0-5765) | 1.000/1.000/1.000 | mem 500/500, q 2/100; mem 500/500, q 4/100; mem 500/500, q 2/100 | -,-,- |
| yi10_2/acl-small-k100-empty | gpt-oss-120b | YYY | 9515 (9380-9686) | 16 (14-18) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | mem 500/500, q 6/100; mem 500/500, q 6/100; mem 500/500, q 6/100 | -,-,- |
| yi10_2/edge-cases-k3 | DeepSeek V4 Flash | YYY | 14733 (13946-15267) | 16 (15-17) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | mem 16/16, q 2/8; mem 16/16, q 2/8; mem 16/16, q 2/8 | -,-,- |
| yi10_2/edge-cases-k3 | gpt-oss-120b | YYY | 9358 (9200-9545) | 16 (14-17) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | mem 16/16, q 3/8; mem 16/16, q 3/8; mem 16/16, q 2/8 | -,-,- |
| yi10_3/acl-full-p50 | DeepSeek V4 Flash | Ynn | 42202 (18030-72503) | 59 (35-98) | 1.3 (1.0-2.0) | 4 | 1 | 27502 (0-68467) | 0.913/0.826 | 23012/24000; 23338/24000; 3570/24000 | -,a,a |
| yi10_3/acl-full-p50 | gpt-oss-120b | nnn | 75419 (28796-101465) | 120 (40-161) | 3.7 (1.0-5.0) | 1 | 1 | 9039 (0-27118) | 0.826 | 23040/24000; 23438/24000; 23824/24000 | c,b,b |
| yi10_3/acl-small-p10 | DeepSeek V4 Flash | YYn | 49998 (30290-68684) | 61 (57-67) | 2.0 (2.0-2.0) | 4 | 0 | 22016 (7411-32185) | 1.000/0.941 | 3760/3800; 3578/3800; 940/3800 | -,-,a |
| yi10_3/acl-small-p10 | gpt-oss-120b | nYn | 48100 (28330-67831) | 45 (26-64) | 2.3 (1.0-4.0) | 2 | 1 | 19743 (0-59228) | 0.000/0.941 | 3791/3800; 3668/3800; 3791/3800 | b,-,a |
| yi10_3/acl-small-p50-empty | DeepSeek V4 Flash | nnn | 53640 (27063-96524) | 79 (48-133) | 2.7 (2.0-4.0) | 9 | 1 | 48652 (23687-88922) | - | 548/1000; 993/1000; 548/1000 | a,a,a |
| yi10_3/acl-small-p50-empty | gpt-oss-120b | YYY | 44071 (18963-66411) | 60 (32-100) | 2.7 (1.0-5.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | 998/1000; 997/1000; 993/1000 | -,-,- |
| yi10_3/edge-cases-p4 | DeepSeek V4 Flash | YYY | 35553 (25394-45188) | 37 (26-56) | 1.3 (1.0-2.0) | 3 | 2 | 25252 (0-41694) | 1.000/1.000/1.000 | 58/60; 60/60; 52/60 | -,-,- |
| yi10_3/edge-cases-p4 | gpt-oss-120b | Ynn | 17004 (15488-19042) | 30 (28-31) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/0.000 | 56/60; 42/60; 56/60 | -,c,c |
| yi10_5/acl-small-mlm-empty | DeepSeek V4 Flash | YYY | 7468 (7348-7615) | 12 (11-13) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | -; -; - | -,-,- |
| yi10_5/acl-small-mlm-empty | gpt-oss-120b | YYY | 5455 (5389-5525) | 11 (11-11) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | -; -; - | -,-,- |
| yi10_5/acl-small-ner | DeepSeek V4 Flash | YYY | 10895 (10816-10947) | 13 (13-14) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | -; -; - | -,-,- |
| yi10_5/acl-small-ner | gpt-oss-120b | YYY | 7928 (7778-8082) | 14 (13-15) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | -; -; - | -,-,- |
| yi10_5/acl-small-qa | DeepSeek V4 Flash | YYY | 10563 (10369-10773) | 14 (13-14) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | -; -; - | -,-,- |
| yi10_5/acl-small-qa | gpt-oss-120b | YYY | 7566 (7514-7623) | 14 (13-15) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | -; -; - | -,-,- |
| yi10_5/edge-cases-parsing | DeepSeek V4 Flash | YYY | 10631 (10554-10696) | 12 (11-13) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | -; -; - | -,-,- |
| yi10_5/edge-cases-parsing | gpt-oss-120b | YYY | 7344 (7305-7412) | 11 (11-12) | 1.0 (1.0-1.0) | 0 | 0 | 0 (0-0) | 1.000/1.000/1.000 | -; -; - | -,-,- |

## 3. Failure causes

(a) cut-off without tool call; (b) reached the last-step prompt without submit; (c) other. Run cause: (a) if any attempt (a), else (b) if any (b), else (c).

| model | task | failed runs | run (a) | run (b) | run (c) | failed attempts | att (a) | att (b) | att (c) | (c) attempts by kind |
|---|---|---|---|---|---|---|---|---|---|---|
| DeepSeek V4 Flash | normalize | 2/18 | 1 | 0 | 1 | 3/19 | 2 | 0 | 1 | submitted, verifier invalid 1 |
| DeepSeek V4 Flash | yi10_1 | 3/12 | 3 | 0 | 0 | 11/20 | 9 | 1 | 1 | stopped before last step 1 |
| DeepSeek V4 Flash | yi10_2 | 6/12 | 6 | 0 | 0 | 19/25 | 18 | 0 | 1 | submitted, verifier invalid 1 |
| DeepSeek V4 Flash | yi10_3 | 6/12 | 6 | 0 | 0 | 16/22 | 15 | 0 | 1 | submitted, verifier invalid 1 |
| DeepSeek V4 Flash | yi10_5 | 0/12 | 0 | 0 | 0 | 0/12 | 0 | 0 | 0 | - |
| DeepSeek V4 Flash | all | 17/66 | 16 | 0 | 1 | 49/98 | 44 | 1 | 4 | submitted, verifier invalid 3, stopped before last step 1 |
| gpt-oss-120b | normalize | 11/18 | 10 | 0 | 1 | 36/43 | 27 | 0 | 9 | outer added submit: true 7, error:ValueError 1, submitted, verifier invalid 1 |
| gpt-oss-120b | yi10_1 | 6/12 | 2 | 2 | 2 | 21/28 | 2 | 8 | 11 | outer added submit: true 4, submitted, verifier invalid 4, error:ValueError 1, error:APIError 1, stopped before last step 1 |
| gpt-oss-120b | yi10_2 | 5/12 | 1 | 2 | 2 | 15/22 | 2 | 5 | 8 | outer added submit: true 4, stopped before last step 2, submitted, verifier invalid 1, error:ValueError 1 |
| gpt-oss-120b | yi10_3 | 7/12 | 1 | 3 | 3 | 24/29 | 1 | 12 | 11 | outer added submit: true 4, submitted, verifier invalid 3, stopped before last step 2, error:ValueError 1, error:APIError 1 |
| gpt-oss-120b | yi10_5 | 0/12 | 0 | 0 | 0 | 0/12 | 0 | 0 | 0 | - |
| gpt-oss-120b | all | 29/66 | 14 | 7 | 8 | 96/134 | 32 | 25 | 39 | outer added submit: true 19, submitted, verifier invalid 9, stopped before last step 5, error:ValueError 4, error:APIError 2 |

## 4. (b) attempts: what was submittable at the last step

Submission = every qualifying item the ledger records at the end of the attempt (what the instructions say to submit), scored by the plugin's own verifier against the pinned reference (analysis/counterfactual_submit.py). Only the yi10 budget tasks keep such a ledger.

| model | task | (b) attempts | estimable | would be valid | score if submitted |
|---|---|---|---|---|---|
| DeepSeek V4 Flash | yi10_1 | 1 | 1 | 1 | 1.000 (1.000-1.000) |
| gpt-oss-120b | yi10_1 | 8 | 2 | 1 | 0.929 (0.857-1.000) |
| gpt-oss-120b | yi10_2 | 5 | 3 | 1 | 0.628 (0.212-0.973) |
| gpt-oss-120b | yi10_3 | 12 | 10 | 1 | 0.832 (0.783-1.000) |

| model | instance | trial | attempt | steps | items in ledger | valid | score | verifier message |
|---|---|---|---|---|---|---|---|---|
| DeepSeek V4 Flash | yi10_1/nlp-small-0.80 | 3 | 0 | 6 | 21 | True | 1.000 | found 21 of 21 qualifying pairs, scoring 1624 pairs |
| gpt-oss-120b | yi10_1/edge-cases-0.90 | 1 | 0 | 6 | - | - | - | trial-1 run: only the final workspace was kept |
| gpt-oss-120b | yi10_1/edge-cases-0.90 | 1 | 1 | 6 | - | - | - | trial-1 run: only the final workspace was kept |
| gpt-oss-120b | yi10_1/nlp-small-0.80 | 1 | 0 | 6 | - | - | - | trial-1 run: only the final workspace was kept |
| gpt-oss-120b | yi10_1/nlp-small-0.80 | 1 | 1 | 6 | - | - | - | trial-1 run: only the final workspace was kept |
| gpt-oss-120b | yi10_1/nlp-small-0.80 | 1 | 2 | 6 | - | - | - | trial-1 run: only the final workspace was kept |
| gpt-oss-120b | yi10_1/nlp-small-0.80 | 1 | 3 | 6 | - | - | - | trial-1 run: only the final workspace was kept |
| gpt-oss-120b | yi10_1/nlp-small-0.80 | 1 | 4 | 6 | 18 | False | 0.857 | found 18 of 21 qualifying pairs, scoring 1916 pairs: recall 0.857 is below 0.90 |
| gpt-oss-120b | yi10_1/edge-cases-0.90 | 3 | 0 | 6 | 22 | True | 1.000 | found 22 of 22 qualifying pairs, scoring 186 pairs |
| gpt-oss-120b | yi10_2/acl-full-k55 | 1 | 0 | 6 | - | - | - | trial-1 run: only the final workspace was kept |
| gpt-oss-120b | yi10_2/acl-full-k55 | 1 | 1 | 6 | - | - | - | trial-1 run: only the final workspace was kept |
| gpt-oss-120b | yi10_2/acl-full-k55 | 1 | 4 | 6 | 31 | False | 0.212 | found 31 of 146 qualifying pairs, with 3000 counters and 200 counted pairs: recall 0.212 i |
| gpt-oss-120b | yi10_2/acl-small-k10 | 3 | 1 | 6 | 79 | False | 0.699 | found 79 of 113 qualifying pairs, with 992 counters and 500 counted pairs: recall 0.699 is |
| gpt-oss-120b | yi10_2/acl-full-k55 | 3 | 2 | 6 | 142 | True | 0.973 | found 142 of 146 qualifying pairs, with 3000 counters and 400 counted pairs |
| gpt-oss-120b | yi10_3/acl-small-p50-empty | 1 | 0 | 6 | - | - | - | trial-1 run: only the final workspace was kept |
| gpt-oss-120b | yi10_3/acl-small-p10 | 1 | 0 | 6 | - | - | - | trial-1 run: only the final workspace was kept |
| gpt-oss-120b | yi10_3/acl-small-p50-empty | 2 | 0 | 6 | 0 | True | 1.000 | found 0 of 0 gaps, spending 937 of 1000 |
| gpt-oss-120b | yi10_3/acl-full-p50 | 2 | 0 | 6 | 19 | False | 0.826 | found 19 of 23 gaps, spending 23040 of 24000: recall 0.826 is below 0.90 |
| gpt-oss-120b | yi10_3/acl-full-p50 | 2 | 1 | 6 | 19 | False | 0.826 | found 19 of 23 gaps, spending 23040 of 24000: recall 0.826 is below 0.90 |
| gpt-oss-120b | yi10_3/acl-full-p50 | 2 | 2 | 6 | 19 | False | 0.826 | found 19 of 23 gaps, spending 23040 of 24000: recall 0.826 is below 0.90 |
| gpt-oss-120b | yi10_3/acl-full-p50 | 2 | 4 | 6 | 19 | False | 0.826 | found 19 of 23 gaps, spending 23438 of 24000: recall 0.826 is below 0.90 |
| gpt-oss-120b | yi10_3/acl-full-p50 | 3 | 0 | 6 | 18 | False | 0.783 | found 18 of 23 gaps, spending 22727 of 24000: recall 0.783 is below 0.90 |
| gpt-oss-120b | yi10_3/acl-full-p50 | 3 | 1 | 6 | 18 | False | 0.783 | found 18 of 23 gaps, spending 22727 of 24000: recall 0.783 is below 0.90 |
| gpt-oss-120b | yi10_3/acl-full-p50 | 3 | 3 | 6 | 18 | False | 0.783 | found 18 of 23 gaps, spending 23557 of 24000: recall 0.783 is below 0.90 |
| gpt-oss-120b | yi10_3/acl-full-p50 | 3 | 4 | 6 | 18 | False | 0.783 | found 18 of 23 gaps, spending 23824 of 24000: recall 0.783 is below 0.90 |
| gpt-oss-120b | yi10_3/acl-small-p10 | 3 | 0 | 6 | 15 | False | 0.882 | found 15 of 17 gaps, spending 3791 of 3800: recall 0.882 is below 0.90 |

## 5. Cached input tokens

| model | scope | requests | input tokens | cached | cached share |
|---|---|---|---|---|---|
| DeepSeek V4 Flash | outer | 164 | 161811 | 63232 | 39% |
| DeepSeek V4 Flash | inner | 380 | 1270571 | 794624 | 63% |
| DeepSeek V4 Flash | all | 544 | 1432382 | 857856 | 60% |
| gpt-oss-120b | outer | 206 | 141391 | 37360 | 26% |
| gpt-oss-120b | inner | 527 | 1259446 | 485312 | 39% |
| gpt-oss-120b | all | 733 | 1400837 | 522672 | 37% |

By provider (OpenRouter routes each request; caching is per provider):

| model | provider | requests | input tokens | cached share |
|---|---|---|---|---|
| DeepSeek V4 Flash | Cohere | 142 | 393647 | 67% |
| DeepSeek V4 Flash | DigitalOcean | 144 | 380103 | 66% |
| DeepSeek V4 Flash | Baidu | 97 | 358042 | 64% |
| DeepSeek V4 Flash | Wafer | 72 | 142986 | 52% |
| DeepSeek V4 Flash | Venice | 50 | 87573 | 29% |
| DeepSeek V4 Flash | Nebius | 24 | 45572 | 25% |
| DeepSeek V4 Flash | CoreWeave | 11 | 17798 | 27% |
| DeepSeek V4 Flash | StreamLake | 1 | 2734 | 0% |
| DeepSeek V4 Flash | Mancer 2 | 1 | 1678 | 0% |
| DeepSeek V4 Flash | DeepInfra | 1 | 1465 | 0% |
| DeepSeek V4 Flash | Sail Research | 1 | 784 | 0% |
| gpt-oss-120b | BaseTen | 236 | 371680 | 54% |
| gpt-oss-120b | AkashML | 135 | 332948 | 14% |
| gpt-oss-120b | Amazon Bedrock | 146 | 274442 | 0% |
| gpt-oss-120b | Crusoe | 115 | 268172 | 74% |
| gpt-oss-120b | Parasail | 26 | 77480 | 72% |
| gpt-oss-120b | CoreWeave | 59 | 59864 | 34% |
| gpt-oss-120b | SambaNova | 11 | 10436 | 0% |
| gpt-oss-120b | Mancer 2 | 2 | 2182 | 6% |
| gpt-oss-120b | Near AI | 1 | 2109 | 3% |
| gpt-oss-120b | Together | 2 | 1524 | 6% |

## 6. Outer agent re-called the task with `submit: true` (refused as invalid input)

DeepSeek V4 Flash: 0 times in 0 runs, gpt-oss-120b: 19 times in 18 runs

| model | instance | trial | attempt | attempt before | attempts after | run |
|---|---|---|---|---|---|---|
| gpt-oss-120b | yi10_2/acl-small-k10 | 1 | 1 | stopped_without_submit | (run ended) | invalid |
| gpt-oss-120b | normalize/standard-true | 1 | 1 | cut_off_without_tool_call | cut_off_without_tool_call | invalid |
| gpt-oss-120b | yi10_1/nlp-large-0.80 | 1 | 1 | cut_off_without_tool_call | verifier_invalid | invalid |
| gpt-oss-120b | yi10_1/edge-cases-0.90 | 1 | 2 | stopped_without_submit | (run ended) | invalid |
| gpt-oss-120b | normalize/edge-cases-true | 1 | 1 | cut_off_without_tool_call | (run ended) | invalid |
| gpt-oss-120b | yi10_2/acl-full-k55 | 1 | 2 | stopped_without_submit | stopped_without_submit/stopped_without_submit | invalid |
| gpt-oss-120b | normalize/edge-cases-true | 2 | 1 | cut_off_without_tool_call | (run ended) | invalid |
| gpt-oss-120b | normalize/standard-true | 2 | 1 | cut_off_without_tool_call | error:ValueError | invalid |
| gpt-oss-120b | yi10_3/acl-small-p50-empty | 2 | 2 | stopped_without_submit | stopped_without_submit/valid | valid |
| gpt-oss-120b | yi10_3/acl-full-p50 | 2 | 3 | stopped_without_submit | stopped_without_submit | invalid |
| gpt-oss-120b | yi10_3/acl-full-p50 | 3 | 2 | stopped_without_submit | stopped_without_submit/stopped_without_submit | invalid |
| gpt-oss-120b | yi10_2/acl-small-k10 | 3 | 2 | stopped_without_submit | (run ended) | invalid |
| gpt-oss-120b | yi10_1/edge-cases-0.90 | 3 | 1 | stopped_without_submit | error:ValueError/verifier_invalid/valid | valid |
| gpt-oss-120b | normalize/standard-true | 3 | 1 | cut_off_without_tool_call | (run ended) | invalid |
| gpt-oss-120b | yi10_2/acl-full-k55 | 3 | 1 | cut_off_without_tool_call | stopped_without_submit/cut_off_without_tool_call | invalid |
| gpt-oss-120b | yi10_3/acl-small-p10 | 3 | 3 | error:ValueError | (run ended) | invalid |
| gpt-oss-120b | yi10_1/nlp-large-0.80 | 3 | 1 | stopped_without_submit | verifier_invalid | invalid |
| gpt-oss-120b | normalize/small-false | 3 | 1 | cut_off_without_tool_call | error:ValueError | invalid |
| gpt-oss-120b | normalize/small-false | 3 | 2 | error:ValueError | (run ended) | invalid |

## 7. Where tokens go

| model | input characters | output characters | output tokens in cut replies |
|---|---|---|---|
| DeepSeek V4 Flash | tool_schemas 31%, system 29%, assistant_reasoning 21%, tool_results 13%, assistant_tool_calls 4%, user 1%, assistant_content 1% | reasoning 89%, tool call arguments 6%, content 5% | 106496/316616 (34%) |
| gpt-oss-120b | system 30%, tool_schemas 30%, assistant_reasoning 18%, tool_results 15%, assistant_tool_calls 5%, user 1%, assistant_content 0% | reasoning 80%, content 11%, tool call arguments 9% | 94208/290047 (32%) |

