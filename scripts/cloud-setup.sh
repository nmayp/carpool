#!/bin/bash
# Carpool in a Claude Code cloud session: run from the environment's setup script, in the folder that holds the
# checkouts (`if [ -d carpool ]; then bash carpool/scripts/cloud-setup.sh; fi`). It installs the package from the
# checkout, loads the plugin from the checkout itself, watched, so a container restored from a saved setup runs the
# branch's current mod, and writes a starting plan, as a fresh container has no history to replay.
# Every step is safe to repeat; a failing step is reported and the session still starts.
here="$(cd "$(dirname "$0")/.." && pwd)"
pip install -q -e "$here" || echo "carpool cloud setup: pip install failed"
carpool install --minimal --no-skill --plugin-dir "$here" || echo "carpool cloud setup: install failed"
carpool plan --start --estimate "${CARPOOL_START_ESTIMATE:-0.159,0.151,0.210}" \
  --plan-estimate "${CARPOOL_START_PLAN_ESTIMATE:-0.167,0.144,0.328}" || echo "carpool cloud setup: plan failed"
exit 0
