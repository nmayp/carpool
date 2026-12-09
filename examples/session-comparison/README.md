# compare a normal coding session

this example asks the agent to fix four small python utilities. it uses the same prompt and
starting revision in both arms. the baseline uses your usual setup with carpool disabled.
the candidate adds the carpool plugin. each utility has its own check.

## prepare two copies

run this from the carpool checkout. use a recent, signed-in claude code cli. keep raw captures
in the temporary directory.

```bash
carpool_repo=$PWD
report_dir=$(mktemp -d)
seed="$report_dir/seed"
mkdir "$seed"
cp "$carpool_repo/examples/session-comparison/fixture/"*.py "$seed/"
git -C "$seed" init -q
git -C "$seed" add -- '*.py'
git -C "$seed" -c user.name=fixture -c user.email=fixture@example.invalid commit -qm fixture
start_revision=$(git -C "$seed" rev-parse HEAD)
git clone -q "$seed" "$report_dir/baseline"
git clone -q "$seed" "$report_dir/candidate"
```

## run the same task twice

disable any existing carpool plugin, skill, or instructions in the baseline. use the same
model, effort, permissions, and ordinary setup on both runs. choose a model available on
your account. the commands below send live requests using your signed-in client.

```bash
task_file="$carpool_repo/examples/session-comparison/task.txt"
model=claude-sonnet-5
effort=low
(
  cd "$report_dir/baseline"
  claude -p --model "$model" --effort "$effort" --permission-mode acceptEdits \
    --output-format json < "$task_file"
) > "$report_dir/baseline.raw.json"
(
  cd "$report_dir/candidate"
  claude -p --model "$model" --effort "$effort" --permission-mode acceptEdits \
    --plugin-dir "$carpool_repo" --output-format json < "$task_file"
) > "$report_dir/candidate.raw.json"
```

you can also work in two interactive sessions and measure their native logs afterward.
keep the two log formats the same. use the same cache label only when the starting
cache conditions were comparable. a fresh session can still use a warm shared cache.

## check and compare

run the original checks against each finished copy. first confirm the tests are unchanged
with `git -C "$report_dir/baseline" diff --exit-code HEAD -- checks.py` and the same command
for `candidate`. a check failure still produces a result and belongs in the report. stop if
a check could not run, the tests changed, or a capture failed.

```bash
for arm in baseline candidate; do
  for check in labels pages tags unique; do
    (
      cd "$report_dir/$arm"
      carpool session check "$check" -- python -m unittest -q "checks.Behavior.test_$check"
    ) > "$report_dir/$arm-$check.json"
  done
  carpool session measure "$report_dir/$arm.raw.json" --client claude-code --task utilities \
    --revision "$start_revision" --effort "$effort" --cache "$cache_conditions" \
    --check-result "$report_dir/$arm-labels.json" --check-result "$report_dir/$arm-pages.json" \
    --check-result "$report_dir/$arm-tags.json" --check-result "$report_dir/$arm-unique.json" \
    > "$report_dir/$arm.json"
done
carpool session status --baseline "$report_dir/baseline.json" --candidate "$report_dir/candidate.json"
```

set `cache_conditions` to a short label for the shared starting conditions before running the
last block. use `carpool session compare` with the same files for the detailed report.
add `--share` to write [aggregate-only Markdown](../../docs/guides/session-measurement.md#share-a-comparison).
keep raw captures private. one pair is a sanity check.
repeat on other tasks and switch the order of the arms before making a broader claim.
