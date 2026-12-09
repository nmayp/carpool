# Carpool research handoff

For optimizer research, start by reading the latest entry in
[the research diary](bench/optimizer_lab/DIARY.md) and checking the local branch
and worktree. The diary is the handoff between accounts. It applies to trials,
failed ideas, and changes of direction as well as successful results.

Append a dated UTC entry **before launching each new theory or experiment**.
Give the hypothesis, what would disprove it, the baseline and quality gate,
and the exact command or evidence path. **Append the outcome as soon as it is
known**, even if the run failed, was interrupted, or barely changed the score.
For long runs append a checkpoint when a usable batch finishes. Record the
completed units, the next unfinished unit, and how to verify or resume it.
If two sessions overlap, identify the experiment by a short descriptive name
and read the latest entries before claiming work or appending an update.

Use repo-relative paths, aggregate measurements, and public fixture identifiers.
Keep private prompts, replies, credentials, personal paths and session IDs out.
Keep portable code, checks, and aggregate evidence with the diary. Make a local
commit at each coherent checkpoint. Respect nmayp's local-only constraint.

## Product direction (decided 2026-12-09)

Carpool is Claude Code first. Keep the other plugins, but label their savings as not measured (one earlier Codex study is the exception). Showcase the Claude Code
results, and lead public claims with the price-weighted bill (cache reads included), not only uncached plus output tokens.
Pin the Claude Code version a claim was measured on and re-check it after releases. Before promoting a number, run a paired
test on a public benchmark (for example a SWE-bench Verified or SkillsBench subset). That needs live runs, which are paused
until nmayp allows them. The theory paper is `docs/paper/carpool-theory.tex` (PDF beside it).
