#!/bin/bash
# Carpool's own copy follows its branch: the copy a cloud environment's setup script clones to /opt/carpool, marked by
# .carpool-follow (which names the branch). The band runs this at a chat's start and at most every 30 minutes after a
# turn; a newer commit lands in the watched plugin folder, which reloads the band, so a saved container or a chat open
# for days runs the newest build. A checkout someone works in has no mark and is left alone.
# Prints "<branch> <commit>" when it moved, nothing when already current; exits non-zero when it could not fetch.
cd "$(dirname "$(readlink -f "$0")")/.." || exit 1 # the copy itself, also when run through a mod's link
[ -f .carpool-follow ] || exit 0
ref="$(head -n 1 .carpool-follow | tr -d '[:space:]')"
[ -n "$ref" ] && [ "$ref" != HEAD ] || ref=main
# the old branch name: its work is merged into main, so a copy marked with it follows main
if [ "$ref" = claude-code-setup ]; then ref=main; echo main > .carpool-follow; fi
if ! git fetch -q --depth 1 origin "$ref" 2>/dev/null; then
  [ "$ref" = main ] && exit 1
  ref=main # the branch was merged and deleted: follow main from now on
  git fetch -q --depth 1 origin main 2>/dev/null || exit 1
  echo main > .carpool-follow
fi
old="$(git rev-parse HEAD)"
new="$(git rev-parse FETCH_HEAD)"
[ "$old" = "$new" ] && exit 0
git reset -q --hard "$new" || exit 1
# the Python package is installed from this folder (pip -e): reinstall only when its dependencies changed
git diff --quiet "$old" "$new" -- pyproject.toml 2>/dev/null || pip install -q -e . >/dev/null 2>&1 || true
# the bands scripts/session-band.sh put in open chats' mods folders are rebuilt from the new commit
[ -f .carpool-mods ] && bash scripts/session-band.sh --refresh
echo "$ref ${new:0:7}"
