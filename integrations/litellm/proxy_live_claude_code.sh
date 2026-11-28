#!/usr/bin/env bash
# Live check: carpool -> LiteLLM proxy -> a real Claude model (through the Claude Code CLI, see
# claude_code_provider.py). Spends real money (about $0.25 for 30 invoices, list price). Needs
# `pip install 'litellm[proxy]'`, a Claude Code login, and carpool importable.
#   bash integrations/litellm/proxy_live_claude_code.sh <workload.json> [n_records] --yes
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
W="${1:?usage: proxy_live_claude_code.sh <workload.json> [n_records] --yes}"; N="${2:-30}"
[[ " $* " == *" --yes "* ]] || { echo "spends real money (~\$0.25 for 30 records); add --yes"; exit 2; }
OUT="${CARPOOL_OUT:-$ROOT/results/suite-live/litellm-proxy-claude-code}"; mkdir -p "$OUT"
TMP="$(mktemp -d)"
export PYTHONPATH="$ROOT:$ROOT/integrations/litellm${PYTHONPATH:+:$PYTHONPATH}"
export LITELLM_MASTER_KEY="sk-local-$(python -c 'import secrets; print(secrets.token_hex(16))')"
export CARPOOL_USAGE_LOG="$OUT/proxy-usage.jsonl"; rm -f "$CARPOOL_USAGE_LOG"
litellm --config "$ROOT/integrations/litellm/config.claude-code.yaml" --port 4000 > "$TMP/proxy.log" 2>&1 &
PX=$!
trap 'kill $PX 2>/dev/null || true' EXIT
for _ in $(seq 1 90); do curl -sf localhost:4000/health/liveliness >/dev/null 2>&1 && break; sleep 1; done
curl -sf localhost:4000/health/liveliness >/dev/null || { echo "proxy did not start; see $TMP/proxy.log"; tail -20 "$TMP/proxy.log"; exit 1; }
python - "$W" "$N" "$OUT" <<'PY'
import json, os, sys
from carpool.extract import extract, score
from carpool.gateway import LiteLLMBackend
from carpool.workload import load_workload
w = load_workload(sys.argv[1]); recs = w.records[: int(sys.argv[2])]
exp = {r.id: r.expected for r in recs}
b = LiteLLMBackend("litellm_proxy/claude-sonnet", workflow=w.name, api_base="http://127.0.0.1:4000",
                   api_key=os.environ["LITELLM_MASTER_KEY"], timeout=900)
rows = {}
for size in (1, 10):
    r = extract(recs, w.instructions, w.schema, b, checks=w.checks, max_batch=size, workers=4)
    s, sc = r.summary(), score(r, exp)
    rows[f"max_batch={size}"] = {**s, "correct": sc["correct"], "n": sc["n"]}
    print(f"max_batch={size}: {s['requests']} requests ({s['retry_requests']} retries), {s['ok']}/{s['records']} ok, "
          f"{sc['correct']}/{sc['n']} correct, ${s['cost_usd']:.4f} (cost as LiteLLM returned it), {s['elapsed_seconds']:.0f}s")
json.dump(rows, open(os.path.join(sys.argv[3], "extract.json"), "w"), indent=2)
PY
sleep 3
echo "proxy callback wrote $(wc -l < "$CARPOOL_USAGE_LOG") usage lines"
python -m carpool.cli audit "$CARPOOL_USAGE_LOG" --top 3 --json "$OUT/audit.json" | tee "$OUT/audit.txt" | head -12
