# Superseded: confounded by Claude Code's prompt cache

This first live run is kept as a record, not as a result. Claude Code caches whole prompts for an hour, so
plans that sent the same prompts as an earlier plan (for example `direct-unchecked` after `direct`, or
`grouped+dedup` after `grouped`) were served partly from that plan's cache, and `contracts` even from a run
made half an hour earlier. Rows with `cached_input_tokens` 0 are true cold measurements; the others are not
comparable. `carpool replay` now tags each plan's prompts so plans cannot share a provider cache
(`provenance.cache_isolation`). The rerun with that fix is in `../2026-11-28-claude-lean-claude-sonnet-5-5/`.
Spend for this run: $6.00 (list price, as Claude Code reported it).
