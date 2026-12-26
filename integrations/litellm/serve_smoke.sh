#!/usr/bin/env bash
# Offline: plain OpenAI-style requests -> LiteLLM proxy -> junyir serve (groups them) -> mock gateway.
# Shows that per-item traffic is grouped with no change to the calling code. No credentials, no cost.
#   bash integrations/litellm/serve_smoke.sh <workload.json> [n]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
W="${1:?usage: serve_smoke.sh <workload.json> [n]}"; N="${2:-24}"
TMP="$(mktemp -d)"
export PYTHONPATH="$ROOT:$ROOT/integrations/litellm${PYTHONPATH:+:$PYTHONPATH}"
export LITELLM_MASTER_KEY="sk-local-$(python -c 'import secrets; print(secrets.token_hex(16))')"
export JUNYIR_USAGE_LOG="$TMP/proxy-usage.jsonl"
python -m junyir.cli mock-gateway "$W" --port 4010 > "$TMP/gw.log" 2>&1 &
GW=$!
python -m junyir.cli serve --upstream http://127.0.0.1:4010/v1 --port 4020 --max-batch 12 --max-wait-ms 400 \
    --log "$TMP/serve-usage.jsonl" > "$TMP/serve.log" 2>&1 &
SV=$!
litellm --config "$ROOT/integrations/litellm/config.serve.yaml" --port 4000 > "$TMP/proxy.log" 2>&1 &
PX=$!
trap 'kill $GW $SV $PX 2>/dev/null || true' EXIT
for _ in $(seq 1 90); do curl -sf localhost:4000/health/liveliness >/dev/null 2>&1 && break; sleep 1; done
python - "$W" "$N" <<'PY'
import json, os, sys, threading, urllib.request
from junyir.workload import load_workload
w = load_workload(sys.argv[1]); recs = w.records[: int(sys.argv[2])]
out = {}
def ask(r):  # what an application already does today: one plain chat request per item
    body = {"model": "extract-model", "messages": [{"role": "system", "content": w.instructions},
                                                   {"role": "user", "content": r.text}]}
    q = urllib.request.Request("http://127.0.0.1:4000/v1/chat/completions", data=json.dumps(body).encode(),
                               headers={"content-type": "application/json",
                                        "authorization": "Bearer " + os.environ["LITELLM_MASTER_KEY"]})
    out[r.id] = json.loads(urllib.request.urlopen(q, timeout=120).read())
ts = [threading.Thread(target=ask, args=(r,)) for r in recs]; [t.start() for t in ts]; [t.join() for t in ts]
grouped = sum(1 for v in out.values() if v.get("junyir", {}).get("grouped"))
print(f"{len(out)} requests answered through LiteLLM; {grouped} were grouped by junyir serve")
PY
stats=$(curl -s localhost:4020/junyir/stats); echo "junyir serve stats: $stats"
