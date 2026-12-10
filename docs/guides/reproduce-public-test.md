# reproduce the public test

The headline result is a paired test on public data. This guide reruns it on your machine: the same 12
[SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) issues, the same
prompts, the same grading, and the same price weights. It uses `claude -p` with your own Claude Code
sign-in or API key. Nothing is sent to anyone but Anthropic.

**What you are checking.** Cost per resolved issue when Claude Code is asked for one subagent per issue,
against `/carpool:helper` with the same issues. In the published run both arms resolved 44 of 48 and the
cost per resolved issue was 54.7% lower with `/carpool:helper` (10th–90th percentile 51.8% to 57.6%).
[Saved results](../../bench/optimizer_lab/results/public-helper-v2.json) · [Plan and gate](../../bench/optimizer_lab/PLAN-public-plugin-test.md)

**What it costs.** The two arms of the published run cost $6.35 and $2.88 at Claude Opus 5.5 list price,
$9.22 in all for 16 sessions. With an API key that is roughly what you pay. On a subscription it counts
against your usage allowance instead. `--budget 8` caps each session at $8.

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

Each `run` starts one session per arm at the same time, six issues per session. The `off` arm has no plugin
and is asked for one subagent per issue. The `on` arm has the plugin and passes the same issues to
`/carpool:helper`. Run four sessions per arm for each Django version, one `run` after another:

```bash
for index in 1 2 3 4; do
  for batch in django30b django31; do
    python -m bench.optimizer_lab.swebench_sessions run --design helper --work "$WORK" \
      --batch "$batch" --index "$index" --arms off on --budget 8
  done
done
```

That is 8 sessions per arm and 48 issue attempts per arm. A session that stops on an API error or a usage
limit is left out of every comparison and listed under `incomplete` in the report. Run it again with the
same `--batch` and `--index`.

## 4. grade and price

```bash
python -m bench.optimizer_lab.swebench_sessions grade  --work "$WORK"
python -m bench.optimizer_lab.swebench_sessions report --work "$WORK" --out "$WORK/report.json"
```

`report` sums every model call of every session, helpers included, and prices it at Opus 5.5 list rates with
cache reads and each cache write at the rate of its lifetime. In `compare`, read `per_resolved` (the cost
in units of one uncached input token, per resolved issue), `resolved`, `saving`, `saving_lower_90`,
`saving_upper_90` and `gate_passed`. Multiply a `per_resolved` value by `usd_per_input_token` for dollars.

## what to expect

| | Published run | Your run |
| --- | ---: | ---: |
| Issues resolved, `off` / `on` | 44/48 and 44/48 | |
| Cost per resolved issue, `off` | $0.1443 | |
| Cost per resolved issue, `on` | $0.0654 | |
| Saving | 54.7% (51.8% to 57.6%) | |

Django 11820 failed in every arm in the published run. The gate was written before the run: no issue lost
against the `off` arm, and a saving of at least 25% at the lower bound.

One repeat of 16 sessions is noisy. The interval above describes how much the result moves when the
sessions are resampled. It does not cover a different day, Claude Code version or model snapshot. A saving
in the same region, with about the same number of issues resolved in both arms, supports the result. A
saving near zero, or fewer issues resolved with the plugin, does not, and we want to know. Say which
Claude Code version you ran.

## share what you got

Open a [replication report](https://github.com/nmayp/carpool/issues/new?template=public-test-replication.yml)
with your Claude Code version, the issues resolved per arm, the cost per resolved issue per arm, and
`gate_passed`. Counts and dollar figures are enough. Leave out transcripts, prompts and paths.

## what this does not show

- It covers 12 Django issues rated "<15 min fix". Other projects, harder issues and other models are untested.
- The saving is against one subagent per issue. Where Claude Code would not launch helpers at all, the plugin
  alone made no measurable difference in an earlier test. [Details](../../README.md#public-benchmark-checks)
- Grading used venvs, not the official Docker harness, so a resolved count here is not a leaderboard score.
