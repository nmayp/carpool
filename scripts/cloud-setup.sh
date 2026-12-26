#!/bin/bash
# Junyir in a Claude Code cloud session: run from the environment's setup script, in the folder that holds the
# checkouts (`if [ -d junyir ]; then bash junyir/scripts/cloud-setup.sh; fi`). It installs the package from the
# checkout, loads the plugin from the checkout itself, watched, so a container restored from a saved setup runs the
# branch's current mod, and writes a starting plan, as a fresh container has no history to replay.
# Every step is safe to repeat; a failing step is reported and the session still starts.
here="$(cd "$(dirname "$0")/.." && pwd)"
# Junyir's own copy (cloned to /opt/junyir, or $JUNYIR_DIR, by an environment's setup script, not a checkout someone
# works in) follows its branch from then on (scripts/follow.sh), so a saved container and a chat open for days update
if [ "$here" = "${JUNYIR_DIR:-/opt/junyir}" ] && [ -d "$here/.git" ]; then
  git -C "$here" rev-parse --abbrev-ref HEAD > "$here/.junyir-follow" 2>/dev/null || echo main > "$here/.junyir-follow"
fi
pip install -q -e "$here" || echo "junyir cloud setup: pip install failed"
junyir install --minimal --no-skill --plugin-dir "$here" || echo "junyir cloud setup: install failed"
junyir plan --start ${JUNYIR_START_ESTIMATE:+--estimate "$JUNYIR_START_ESTIMATE"} \
  ${JUNYIR_START_PLAN_ESTIMATE:+--plan-estimate "$JUNYIR_START_PLAN_ESTIMATE"} || echo "junyir cloud setup: plan failed"
exit 0
