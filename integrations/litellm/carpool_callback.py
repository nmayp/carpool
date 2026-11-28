"""LiteLLM proxy callback: `callbacks: carpool_callback.usage_logger` in config.yaml (this file sits next to it).

Writes one carpool usage line per request to $CARPOOL_USAGE_LOG (default carpool-usage.jsonl), with prompts
reduced to hashes. Clients name the workflow with request metadata: {"metadata": {"carpool_workflow": "..."}}.
"""
import os

from carpool.gateway import CarpoolUsageLogger

usage_logger = CarpoolUsageLogger(os.environ.get("CARPOOL_USAGE_LOG", "carpool-usage.jsonl"))
