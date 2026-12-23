#!/bin/bash
# Carpool's band in a cloud chat that is already open. A new chat gets the plugin from its environment's setup script;
# one already running cannot load it, as a remote chat has no /reload-plugins. Claude Code's mods folder can: once the
# chat has loaded the plugin-authoring skill, a mod written there loads when the turn ends (the person turns mods on
# once, unless the chat's permission mode does). So, in that chat, after loading the skill:
#
#   r=claude-code-setup; git ls-remote --exit-code --heads https://github.com/nmayp/carpool $r >/dev/null 2>&1 || r=main
#   [ -d /opt/carpool/.git ] || git clone -q --depth 1 -b $r https://github.com/nmayp/carpool /opt/carpool
#   bash /opt/carpool/scripts/session-band.sh
#
# It installs the package from Carpool's own copy, writes a starting plan where there is none, and puts the band in the
# chat's mods folder as "carpool-band" (its module, renamed so it never clashes with a plugin named carpool). The copy
# follows its branch (scripts/follow.sh), which refreshes every mod made here, so the open chat keeps updating.
# `session-band.sh --refresh` rebuilds those mods from the copy; follow.sh runs it after each move. Safe to repeat.
here="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
list="$here/.carpool-mods"

make_mod() { # $1: the mod folder; written beside it, then moved in, so the watch never loads half a module
  local dest="$1" tmp="$1.new.$$"
  rm -rf "$tmp" && mkdir -p "$tmp/.claude-plugin" "$tmp/hooks" "$tmp/types" || return 1
  printf '%s\n' '{"name":"carpool-band","version":"0.1.0","description":"The Carpool band above the prompt, from Carpool'"'"'s own copy","types":"./types/index.d.ts"}' > "$tmp/.claude-plugin/plugin.json"
  printf '%s\n' '{"modules":["./register.tsx"]}' > "$tmp/hooks/hooks.json"
  sed "s/plugin: 'carpool'/plugin: 'carpool-band'/g" "$here/hooks/register.tsx" > "$tmp/hooks/register.tsx" || return 1
  sed "s/^\(\s*\)carpool: {/\1'carpool-band': {/" "$here/types/index.d.ts" > "$tmp/types/index.d.ts" || return 1
  ln -s "$here/carpool" "$tmp/carpool"
  ln -s "$here/scripts" "$tmp/scripts"
  [ -f "$here/.carpool-follow" ] && ln -s "$here/.carpool-follow" "$tmp/.carpool-follow"
  rm -rf "$dest.old.$$"; [ -e "$dest" ] && mv "$dest" "$dest.old.$$"
  mv "$tmp" "$dest" && rm -rf "$dest.old.$$"
}

if [ "$1" = --refresh ]; then
  [ -f "$list" ] || exit 0
  while IFS= read -r d; do [ -n "$d" ] && [ -d "$d" ] && make_mod "$d"; done < "$list"
  exit 0
fi

# a chat that started with Carpool's plugin (its environment's setup script) has the band already: never a second one
case ":${CLAUDE_CODE_PLUGIN_DIRS:-}:" in *carpool*) echo "carpool band: this chat already runs Carpool's plugin"; exit 0;; esac
sid="${CLAUDE_CODE_SESSION_ID:-}"
[ -n "$sid" ] || { echo "carpool band: no chat id here (CLAUDE_CODE_SESSION_ID); run this inside the chat"; exit 1; }
# Carpool's own copy follows its branch; a checkout someone works in is never marked
if [ "$here" = "${CARPOOL_DIR:-/opt/carpool}" ] && [ -d "$here/.git" ] && [ ! -f "$here/.carpool-follow" ]; then
  git -C "$here" rev-parse --abbrev-ref HEAD > "$here/.carpool-follow" 2>/dev/null || echo main > "$here/.carpool-follow"
fi
command -v carpool >/dev/null 2>&1 || pip install -q -e "$here" >/dev/null 2>&1 || echo "carpool band: pip install failed"
[ -f "$HOME/.carpool/plan-start.json" ] || carpool plan --start --estimate "${CARPOOL_START_ESTIMATE:-0.189,0.183,0.272}" \
  --plan-estimate "${CARPOOL_START_PLAN_ESTIMATE:-0.189,0.169,0.375}" >/dev/null 2>&1 || echo "carpool band: plan failed"
dest="$HOME/.claude/dev-mods/$sid/carpool-band"
mkdir -p "$(dirname "$dest")" && make_mod "$dest" || { echo "carpool band: could not write the mod"; exit 1; }
grep -qxF "$dest" "$list" 2>/dev/null || echo "$dest" >> "$list"
echo "carpool band: written to this chat's mods; it loads when this turn ends"
