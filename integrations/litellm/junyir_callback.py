"""LiteLLM proxy callback: `callbacks: junyir_callback.usage_logger` in config.yaml (this file sits next to it).

Writes one junyir usage line per request to $JUNYIR_USAGE_LOG (default junyir-usage.jsonl), with prompts
reduced to hashes. Clients name the workflow with request metadata: {"metadata": {"junyir_workflow": "..."}}.
"""
import os

from junyir.gateway import JunyirUsageLogger

usage_logger = JunyirUsageLogger(os.environ.get("JUNYIR_USAGE_LOG", "junyir-usage.jsonl"))
