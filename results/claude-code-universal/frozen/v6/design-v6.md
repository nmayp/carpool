# 5-minute cache test of the Claude Code plugin, v6 (frozen before any chat starts)

Purpose: v5 (60 chats, 220 of 220 exercises passed in both arms) found the saving holds on a setup with many unused
connectors (long: 35.6%, lower bound 31.4%) but not on a lean one (lean-long 1.4%, bound -5.5%; lean-short 4.4%,
bound 2.5%), because a lean setup has nothing unused to cut and half its bill is 1-hour cache writes. This test asks
whether adding 5-minute cache writes (FORCE_PROMPT_CACHING_5M=1, the setting `carpool code` turns on by default and
turns off for projects whose 5-60 minute pauses make it lose) brings the lean families to a lower bound >= 15%.

Plan: runplan-v6.jsonl, built by build_v6.py from the frozen v5 plan (runplan-univ.jsonl): its 40 lean-long and
lean-short rows, with the same exercises, pairs, modes and arm order, renumbered 1-40.
Arms: lean (commit f7bd608, as in v5: startup-audit and startup-text only, emulating a setup with nothing unused to
cut) vs all5m (07777c6: v5's "all" commit, every lever, plus .claude/settings.json with
env FORCE_PROMPT_CACHING_5M=1). The difference is what Carpool gives a person on a lean setup, 5-minute writes included.
A one-chat smoke check (lean-short hexadecimal, step 1, arm all5m, not part of the test) showed 5-minute writes in
the cloud environment: ephemeral_5m 332, ephemeral_1h 0 on its last request.

Modes as in v5: positions 0, 3, 6 and 9 of each family interactive (step 2 sent at least 65 minutes after step 1
ended, so both caches are cold), the rest queued (step 2 at once). Pauses of 5-60 minutes, where 5-minute writes cost
more and `carpool code` switches them off, are not run: the loss there is the arithmetic of one rewrite at 2.5x per
cold prefix and is reported as a limit, not as a measured saving.

Hidden check, cost, token check and decision rule as in v5 (cost: Claude Code's list price of steps 1 and 2 from its
result after step 2, grading left out; token check at Sonnet 5.6 list rates incl. 5-minute writes at $2.50 per
million). Universal for lean setups only if both families clear a one-sided 95% lower bound >= 15% on total spend and
on cost per pass, with zero lost passes. Lost-pass bound for this test alone (55 exercise pairs) and pooled with v4
and v5 (320).

Missing data as in v5; no early stop, no reruns. At most 22 chats live at once (16 interactive, 6 queued).

Known limits: as v5; plus the cloud client was 2.1.356 at the smoke check (2.1.355 in v5), so v5 and v6 numbers are
compared only through their own paired arms; 5-60 minute pauses not measured.
