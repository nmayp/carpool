"""A LiteLLM custom provider that answers through the Claude Code CLI (`claude -p`, lean harness).

It lets the LiteLLM proxy front a real Claude model when no provider API key is at hand but a Claude Code
login is: carpool -> LiteLLM proxy -> this handler -> `claude -p`. Used by `proxy_live_claude_code.sh`.
Usage and cost come from Claude Code's own JSON report (list price, not an invoice). Not for production:
one subprocess per request.
"""
import asyncio

import litellm
from litellm import CustomLLM

from carpool.agents import ClaudeCodeBackend

LEAN = '--tools "" --system-prompt "Answer the user\'s tasks exactly as instructed."'


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return ""


class ClaudeCodeLLM(CustomLLM):
    def completion(self, model, messages, *args, **kwargs):
        model_response = kwargs.get("model_response") or litellm.ModelResponse()
        name = model.split("/", 1)[-1]
        prompt = "\n\n".join(_text(m.get("content")) for m in messages)  # system (shared prefix) first
        c = ClaudeCodeBackend(name, extra=LEAN)(prompt)
        model_response.choices[0].message.content = c.text
        model_response.model = c.model or name
        usage = litellm.Usage(prompt_tokens=c.input_tokens, completion_tokens=c.output_tokens,
                              total_tokens=c.input_tokens + c.output_tokens)
        usage.prompt_tokens_details = litellm.types.utils.PromptTokensDetailsWrapper(cached_tokens=c.cached_input_tokens)
        model_response.usage = usage
        model_response._hidden_params["response_cost"] = c.cost_usd
        model_response._hidden_params["carpool_reported_cost"] = c.cost_usd
        return model_response

    async def acompletion(self, model, messages, *args, **kwargs):
        return await asyncio.to_thread(self.completion, model, messages, *args, **kwargs)


handler = ClaudeCodeLLM()
