#!/bin/bash
# Carpool in a Claude Code cloud session: run from the environment's setup script, in the folder that holds the
# checkouts (`if [ -d carpool ]; then bash carpool/scripts/cloud-setup.sh; fi`). It installs the package from the
# checkout, loads the plugin from the checkout itself, watched, so a container restored from a saved setup runs the
# branch's current mod, and writes a starting plan, as a fresh container has no history to replay.
# Every step is safe to repeat; a failing step is reported and the session still starts.
here="$(cd "$(dirname "$0")/.." && pwd)"
# Carpool's own copy (cloned to /opt/carpool, or $CARPOOL_DIR, by an environment's setup script, not a checkout someone
# works in) follows its branch from then on (scripts/follow.sh), so a saved container and a chat open for days update
if [ "$here" = "${CARPOOL_DIR:-/opt/carpool}" ] && [ -d "$here/.git" ]; then
  git -C "$here" rev-parse --abbrev-ref HEAD > "$here/.carpool-follow" 2>/dev/null || echo main > "$here/.carpool-follow"
fi
pip install -q -e "$here" || echo "carpool cloud setup: pip install failed"
carpool install --minimal --no-skill --plugin-dir "$here" || echo "carpool cloud setup: install failed"
carpool plan --start ${CARPOOL_START_ESTIMATE:+--estimate "$CARPOOL_START_ESTIMATE"} \
  ${CARPOOL_START_PLAN_ESTIMATE:+--plan-estimate "$CARPOOL_START_PLAN_ESTIMATE"} || echo "carpool cloud setup: plan failed"
exit 0
