# X5: Sonnet 5.5 as verifier of Haiku's `shots:4` answers: **fails the cost bar on every set**

Method (`bench/suite/sonnet_verify.py`): the held-out records and Haiku's answers are the saved `direct+shots:4` answers of
`../x2-shots/` run 1 (no new Haiku calls). Sonnet 5.5 sees the record, the task, the schema and Haiku's answer, and replies
`{"verdict":"ok"}` or `{"verdict":"fix","answer":{...}}`. The final answer is Haiku's on `ok`, Sonnet's correction otherwise.
The shared prefix (task and schema) is sent as a cacheable block. Scored against the saved Sonnet direct answers on the same
held-out records. Verifier spend: $1.10 (estimate before running: at most $0.82 without caching).

| set (n) | Haiku + shots:4 | + Sonnet verifier | Sonnet direct | net vs direct | corrections by Sonnet | won / broke | verifier $ | total $ (shots + verifier) | direct $ | saving vs direct |
|---|---|---|---|---|---|---|---|---|---|---|
| CLINC150 (138) | 129 | 132 | 132 | 0 | 5 | 4 / 1 | 0.174 | 0.202 | 0.445 | 55% |
| BFCL (105) | 99 | 99 | 100 | -1 | 2 | 1 / 1 | 0.176 | 0.205 | 0.198 | -4% |
| CUAD (102) | 61 | 63 | 62 | +1 | 13 | 3 / 1 | 0.558 | 0.641 | 0.447 | -43% |
| Banking77 (96) | 74 | 70 | 68 | +2 | 13 | 3 / 7 | 0.193 | 0.215 | 0.331 | 35% |

Pre-registered criterion (net loss at most 2 **and** at least 60% cheaper): quality passes on all four sets (net 0, -1, +1, +2),
cost fails on all four (55%, -4%, -43%, 35%). **X5 does not work.**

Why the cost fails: Sonnet's input price is the same per token as the record's direct call, and it reads the record and Haiku's
answer every time, while its output (the verdict) is short. The verifier's input on CUAD is about 120k tokens, nearly the same
as direct's 156k. Caching the prefix did not change this, because the record text dominates the input. A verifier costs about as
much as the Sonnet call it was meant to replace.

What the verifier does do: it rubber-stamps less than one might fear. It changed 2 to 13 answers per set and fixed 1 to 3 Haiku
errors per set, but broke 1 to 7 correct answers (Banking77: 7 broken). Net quality is equal to direct, so the verifier is not
the problem for quality; the problem is that checking costs as much as answering.

Parse failures: 0 on every set (every verdict was valid JSON). Per-record verdicts and corrected answers are in `<set>.json`
(`answers`, `verdicts`); the per-set summary is `summary.json`.
