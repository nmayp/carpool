#!/usr/bin/env bash
# End-to-end check of the LiteLLM proxy integration, offline: carpool -> LiteLLM proxy -> carpool mock gateway.
# Needs `pip install 'litellm[proxy]'` and carpool importable. No provider credentials, no cost.
#   bash integrations/litellm/proxy_smoke.sh <workload.json>
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
W="${1:?usage: proxy_smoke.sh <workload.json>}"
TMP="$(mktemp -d)"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
export LITELLM_MASTER_KEY="sk-local-$(python -c 'import secrets; print(secrets.token_hex(16))')"
export CARPOOL_USAGE_LOG="$TMP/proxy-usage.jsonl"
python -m carpool.cli mock-gateway "$W" --port 4010 --log "$TMP/gateway-usage.jsonl" > "$TMP/gateway.log" 2>&1 &
GW=$!
litellm --config "$ROOT/integrations/litellm/config.yaml" --port 4000 > "$TMP/proxy.log" 2>&1 &
PX=$!
trap 'kill $GW $PX 2>/dev/null || true' EXIT
for _ in $(seq 1 90); do curl -sf localhost:4000/health/liveliness >/dev/null 2>&1 && break; sleep 1; done
curl -sf localhost:4000/health/liveliness >/dev/null || { echo "proxy did not start; see $TMP/proxy.log"; exit 1; }
python - "$W" <<'PY'
import os, sys
from carpool.extract import extract
from carpool.gateway import LiteLLMBackend
from carpool.workload import load_workload
w = load_workload(sys.argv[1])
recs = w.records[:30]
b = LiteLLMBackend("litellm_proxy/mock-large", workflow=w.name, api_base="http://127.0.0.1:4000",
                   api_key=os.environ["LITELLM_MASTER_KEY"])
for size in (1, 10):
    r = extract(recs, w.instructions, w.schema, b, checks=w.checks, max_batch=size)
    s = r.summary()
    print(f"max_batch={size}: {s['requests']} requests, {s['ok']}/{s['records']} ok, ${s['cost_usd']:.4f} (LiteLLM-reported)")
PY
sleep 3
echo "proxy callback wrote $(wc -l < "$CARPOOL_USAGE_LOG") usage lines; gateway saw $(wc -l < "$TMP/gateway-usage.jsonl") requests"
python -m carpool.cli audit "$CARPOOL_USAGE_LOG" --top 3
