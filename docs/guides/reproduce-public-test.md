# reproduce the public test

The public check is a paired test on public data. This guide reruns it on your machine: the same 12
[SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) issues, the same
prompts, the same grading, and the same price weights. It uses `claude -p` with your own Claude Code
sign-in or API key. Nothing is sent to anyone but Anthropic.

**What you are checking.** Cost per resolved issue in three arms on the same issues: Claude Code doing them
itself (no plugin, no request for helpers), Claude Code asked for one subagent per issue, and `/carpool:helper`.
In the published run every arm resolved 44 of 48 and the cost per resolved issue was $0.0435, $0.1443 (3.3 times)
and $0.0654 (1.5 times). So `/carpool:helper` cost 54.7% less than one subagent per issue and 50.2% more than
Claude Code on its own.
[Saved results](../../bench/optimizer_lab/results/public-own-arm.json) · [Gate fixed before the run](../../bench/optimizer_lab/results/public-helper-v2.json)
(the four conditions of the [first plugin test](../../bench/optimizer_lab/results/public-plugin-test.json), whose plugin
saved 0.3% and failed them)

**What it costs.** The three arms of the published run cost $1.92, $6.35 and $2.88 at Claude Opus 5.5 list
price, $11.14 in all for 24 sessions. With an API key that is roughly what you pay. On a subscription it counts
against your usage allowance instead. `--budget 8` is passed to Claude Code as `--max-budget-usd 8`, which stops a
session once it has spent $8; its last call can take it past that. So 24 sessions could pass $192 in the worst case,
plus any session you run again; the published run spent $11.14.

**What the sessions can touch.** They run `claude -p` on your machine, not in a sandbox, with your `HOME` and a fresh
Claude Code config folder, in `acceptEdits` mode with Bash, file edits and helpers allowed and web tools denied. Each
works in its own folder under your work folder, with a fresh copy of each of its six issues' repositories, but a
Bash command can reach anything your user can. Run it in a throwaway account or container if that matters to you.

**Check the published figures first, for free.** From a checkout, with `pip install pytest`:

```bash
python3 -m pytest -q tests/test_swebench_sessions.py -k recomputes   # the saved results, from their own sessions
python3 -m pytest -q tests/test_growth_assets.py                     # the figures above, against those results
```

Both take a few seconds and make no model calls.

## before you start

- **Claude Code 2.1.341.** The published numbers were measured on it, and a newer release can change how
  helpers are launched. Install it with `npm install -g @anthropic-ai/claude-code@2.1.341`, then check
  `claude --version`. The driver runs every session on `claude-opus-5-5`.
- **A checkout of this repository** at the commit you want to test. The `on` arm uses the plugin files of
  your working tree, so the checkout is what you are testing.
- **Git, [uv](https://docs.astral.sh/uv/) and Python 3.10 or newer.** uv builds one Python environment per
  Django version to grade the fixes. Install the one extra reader the driver needs with `pip install pyarrow`.
- **Network access** to GitHub (each issue's source at its base commit), Hugging Face (the dataset) and PyPI.
- **A work folder** with room for the Django mirror, the environments and every session's transcripts. Our
  three-arm run left 11 GB, so allow about that much. Transcripts can contain your prompts and paths, so keep
  the folder private.

```bash
git clone https://github.com/nmayp/carpool.git
cd carpool
pip install pyarrow
export WORK=$HOME/carpool-public-test
```

## 1. check the grader

Grading runs in venvs, not in the official SWE-bench Docker harness. Before trusting it, make sure it
resolves each issue's official fix and rejects an empty change. This step also downloads the dataset into
`$WORK` and checks it against a pinned hash (sha256
`a45b1fe4e2f0c8390b2b2938ac83e92ed5979000856808f3679c07812e9e6dcd`); the driver stops if the hash differs. The saved
result is [swebench-heldout-validation.json](../../bench/optimizer_lab/results/swebench-heldout-validation.json).

```bash
mkdir -p "$WORK"
python -m bench.optimizer_lab.swebench_grade validate --work "$WORK" --fixture bench/optimizer_lab/fixtures/swebench_verified_heldout.json
```

## 2. check the issues

The 12 issues come from a fixed rule, written down before any session ran: the next six Django 3.0 issues
rated "<15 min fix" after the six Django 3.0 issues of the first test, and the first six for Django 3.1. This
command applies the rule to the dataset and must reproduce the committed list byte for byte.

```bash
python -m bench.optimizer_lab.swebench_select --heldout --parquet "$WORK/SWE-bench_Verified-test.parquet" --out "$WORK/heldout.json"
cmp "$WORK/heldout.json" bench/optimizer_lab/fixtures/swebench_verified_heldout.json && echo same issues
```

## 3. run the sessions

Each `run` starts one session per arm at the same time, six issues per session. The `own` arm has no plugin
and no request for helpers, so Claude Code fixes the issues itself. The `off` arm has no plugin and is asked for
one subagent per issue. The `on` arm has the plugin of your working tree and
passes the same issues to `/carpool:helper`. That is not the plugin of the published run: its sessions record the
plugin's files by hash (`deaa253a…` for `on`, and `c750fe7c…` for `on2`, the arm this step stands for), no commit of this repository reproduces either
hash, and the plugin has changed a lot since. So a run today measures this checkout's plugin against the same two
plain arms. `--plugin-rev on=REV` runs the plugin of another commit instead. Run four sessions per arm for each Django version, one `run` after
another:

```bash
for index in 1 2 3 4; do
  for batch in django30b django31; do
    python -m bench.optimizer_lab.swebench_sessions run --design helper --work "$WORK" \
      --batch "$batch" --index "$index" --arms own off on --budget 8
  done
done
```

That is 8 sessions per arm and 48 issue attempts per arm, 24 sessions in all. A session that stops on an API error or a usage
limit is left out of every comparison and listed under `incomplete` in the report. Run it again with the
same `--batch` and `--index`.

## 4. grade and price

```bash
python -m bench.optimizer_lab.swebench_sessions grade  --work "$WORK"
python -m bench.optimizer_lab.swebench_sessions report --work "$WORK" --out "$WORK/report.json"
```

`report` sums every model call of every session, helpers included, and prices it at Opus 5.5 list rates with
cache reads and each cache write at the rate of its lifetime. `compare` is `on` against `off`, and
`comparisons.on_vs_own` and `comparisons.off_vs_own` are each against `own`. In each, read `per_resolved` (the
cost in units of one uncached input token, per resolved issue; `off` is the base arm of the pair, `on` the
other), `resolved`, `saving`, `saving_lower_90` and `saving_upper_90`. A negative `saving` is a cost increase.
Multiply a `per_resolved` value by `usd_per_input_token` for dollars.

## what to expect

| | Published run | Your run |
| --- | ---: | ---: |
| Issues resolved, `own` / `off` / `on` | 44/48, 44/48 and 44/48 | |
| Cost per resolved issue, `own` | $0.0435 | |
| Cost per resolved issue, `off` | $0.1443 | |
| Cost per resolved issue, `on` | $0.0654 | |
| `on` against `off`, saving | 54.7% (51.8% to 57.6%) | |
| `on` against `own`, saving | −50.2% (−59.2% to −41.8%) | |

The published `on` is the arm saved as `on2`: read `comparisons.on2_vs_off` and `comparisons.on2_vs_own` in the
saved results. The saved file's own `compare`, and its arm named `on`, are an earlier helper that saved 12.2% against
`off` and failed the gate; in your report, `compare` is your `on`.

Django 11820 failed in every arm in the published run. The gate was written before the run and covers `on`
against `off`: no issue lost, and a saving of at least 25% at the lower bound. The `own` arm was added afterwards,
with its hypothesis written down before any session ran, and its sessions ran about 1.5 hours after the others.

One repeat of 24 sessions is noisy. The interval above describes how much the result moves when the
sessions are resampled. It does not cover a different day, Claude Code version or model snapshot. A saving
of `on` against `off` in the same region, `on` costing more than `own`, and about the same number of issues
resolved in every arm supports the result. `on` costing less than `own`, or fewer issues resolved with the plugin,
does not, and we want to know. Say which Claude Code version you ran.

## share what you got

Open a [replication report](https://github.com/nmayp/carpool/issues/new?template=public-test-replication.yml)
with your Claude Code version, the issues resolved per arm, the cost per resolved issue per arm, and
`gate_passed`. Counts and dollar figures are enough. Leave out transcripts, prompts and paths.

## what this does not show

- It covers 12 Django issues rated "<15 min fix". Other projects, harder issues, parallel or long work, and other
  models are untested. Delegating may pay off there.
- The 54.7% is against one subagent per issue, a baseline the prompt asks for. Against Claude Code doing the issues
  itself, `/carpool:helper` cost more. Where Claude Code would not launch helpers at all, the plugin alone made no
  measurable difference in an earlier test. [Details](../CLAUDE-CODE-RESULTS.md#public-benchmark-checks)
- Grading used venvs, not the official Docker harness, so a resolved count here is not a leaderboard score.
