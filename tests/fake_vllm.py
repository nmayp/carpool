"""A stand-in for the parts of vLLM that `gpu_arms.run` uses, driven by a scripted agent, for offline dry runs.

Character-level tokens (special tokens get their own ids). `POLICY(prompt_text, seed)` returns the assistant text for one
request; the engine returns it at once, followed by <|im_end|>.
"""
from __future__ import annotations

import types

SPECIALS = ["<|im_start|>", "<|im_end|>", "<|endoftext|>", "<think>", "</think>"]
POLICY = None


class Tokenizer:
    def get_vocab(self):
        return {s: k + 1 for k, s in enumerate(SPECIALS)}

    def encode(self, text, add_special_tokens=False):
        ids, i = [], 0
        while i < len(text):
            for k, s in enumerate(SPECIALS):
                if text.startswith(s, i):
                    ids.append(k + 1)
                    i += len(s)
                    break
            else:
                ids.append(ord(text[i]) + 10)
                i += 1
        return ids

    def decode(self, ids):
        return "".join(SPECIALS[t - 1] if 1 <= t <= len(SPECIALS) else chr(t - 10) for t in ids)


class SamplingParams:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class Engine:
    """Answers each request with POLICY's text. A request cut at max_tokens finishes with reason "length"; a later request
    whose prompt is an earlier prompt plus the start of its answer gets the rest of that answer (the runner's phase 2)."""

    def __init__(self, tok):
        self.tok, self.queue, self.scripted = tok, [], []

    def add_request(self, rid, prompt, params):
        ids_in = list(prompt["prompt_token_ids"])
        full = None
        for start, answer in self.scripted:
            k = len(ids_in) - len(start)
            if k > 0 and ids_in[:len(start)] == start and answer[:k] == ids_in[len(start):]:
                full = answer[k:]
                break
        if full is None:
            full = self.tok.encode(POLICY(self.tok.decode(ids_in), params.seed))
            self.scripted.append((ids_in, full))
        self.queue.append((rid, full[:params.max_tokens], len(full) > params.max_tokens))

    def has_unfinished_requests(self):
        return bool(self.queue)

    def step(self):
        out, self.queue = self.queue, []
        return [types.SimpleNamespace(request_id=rid, finished=True, outputs=[types.SimpleNamespace(
            token_ids=ids if cut else ids + [2], finish_reason="length" if cut else "stop", stop_reason=None)])
            for rid, ids, cut in out]


class LLM:
    def __init__(self, *args, **kw):
        self.tok = Tokenizer()
        self.llm_engine = Engine(self.tok)

    def get_tokenizer(self):
        return self.tok


def install():
    import sys
    module = types.ModuleType("vllm")
    module.LLM, module.SamplingParams = LLM, SamplingParams
    sys.modules["vllm"] = module
    return module
