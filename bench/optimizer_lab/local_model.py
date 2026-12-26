"""Minimal local runner for a Qwen3 ONNX export (transformers.js layout) on the installed onnxruntime, CPU only.

Pieces: a pure-Python byte-level BPE tokenizer read from the model's tokenizer.json (no tokenizer package), and a
generation loop that keeps the KV cache of the previous call and reuses the longest common token prefix, the way a
provider prefix cache would. Sampling follows the model card for thinking mode (temperature 0.6, top-p 0.95, top-k 20).
Weights are data: the model directory is passed in, nothing is executed from it.
"""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np

# Qwen2/3 pre-tokenizer pattern with \p{L} -> [^\W\d_] and \p{N} -> \d (exact for ASCII code; approximate for rare scripts).
_L, _N = r"[^\W\d_]", r"\d"
PATTERN = re.compile(
    r"(?i:'s|'t|'re|'ve|'m|'ll|'d)"
    rf"|(?:[^\r\n\w]|_)?{_L}+"
    rf"|{_N}"
    r"| ?(?:[^\s\w]|_)+[\r\n]*"
    r"|\s*[\r\n]+"
    r"|\s+(?!\S)"
    r"|\s+")


def _bytes_to_unicode():
    bs = list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1)) + list(range(ord("®"), ord("ÿ") + 1))
    cs = bs[:]
    n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b)
            cs.append(256 + n)
            n += 1
    return dict(zip(bs, map(chr, cs)))


class Tokenizer:
    def __init__(self, path):
        spec = json.loads(Path(path).read_text(encoding="utf-8"))
        model = spec["model"]
        self.vocab = model["vocab"]
        self.inverse = {i: t for t, i in self.vocab.items()}
        merges = [tuple(m.split(" ", 1)) if isinstance(m, str) else tuple(m) for m in model["merges"]]
        self.ranks = {pair: r for r, pair in enumerate(merges)}
        self.added = {t["content"]: t["id"] for t in spec.get("added_tokens", [])}
        for content, ident in self.added.items():
            self.inverse[ident] = content
        self.special = re.compile("(" + "|".join(re.escape(t) for t in sorted(self.added, key=len, reverse=True)) + ")")
        self.byte_encoder = _bytes_to_unicode()
        self.byte_decoder = {v: k for k, v in self.byte_encoder.items()}
        self._bpe = lru_cache(maxsize=200_000)(self._bpe_uncached)

    def _bpe_uncached(self, word: str) -> tuple:
        parts = list(word)
        while len(parts) > 1:
            best, rank = None, None
            for i in range(len(parts) - 1):
                r = self.ranks.get((parts[i], parts[i + 1]))
                if r is not None and (rank is None or r < rank):
                    best, rank = i, r
            if best is None:
                break
            parts[best:best + 2] = [parts[best] + parts[best + 1]]
        return tuple(self.vocab[p] for p in parts)

    def encode(self, text: str) -> list[int]:
        ids = []
        for piece in self.special.split(text):
            if not piece:
                continue
            if piece in self.added:
                ids.append(self.added[piece])
                continue
            piece = unicodedata.normalize("NFC", piece)
            for word in PATTERN.findall(piece):
                ids.extend(self._bpe("".join(self.byte_encoder[b] for b in word.encode("utf-8"))))
        return ids

    def decode(self, ids) -> str:
        out, buffer = [], []
        for i in ids:
            token = self.inverse.get(int(i), "")
            if int(i) in self.added.values():
                if buffer:
                    out.append(bytes(buffer).decode("utf-8", errors="replace"))
                    buffer = []
                out.append(token)
            else:
                buffer.extend(self.byte_decoder[c] for c in token)
        if buffer:
            out.append(bytes(buffer).decode("utf-8", errors="replace"))
        return "".join(out)


class Model:
    """Greedy-free sampler with KV reuse across calls. Not thread-safe."""

    def __init__(self, model_dir, threads: int = 4):
        import onnxruntime as ort

        model_dir = Path(model_dir)
        config = json.loads((model_dir / "config.json").read_text())
        self.layers = config["num_hidden_layers"]
        self.kv_heads = config["num_key_value_heads"]
        self.head_dim = config.get("head_dim") or config["hidden_size"] // config["num_attention_heads"]
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(str(model_dir / "onnx" / "model_q4.onnx"), options, providers=["CPUExecutionProvider"])
        self.inputs = {i.name: i for i in self.session.get_inputs()}
        self.kv_dtype = np.float16 if "float16" in self.inputs["past_key_values.0.key"].type else np.float32
        self.tokenizer = Tokenizer(model_dir / "tokenizer.json")
        self.cached_ids: list[int] = []
        self.past = None

    def _empty_past(self):
        shape = (1, self.kv_heads, 0, self.head_dim)
        return [(np.zeros(shape, self.kv_dtype), np.zeros(shape, self.kv_dtype)) for _ in range(self.layers)]

    def _run(self, ids: list[int], past):
        start = past[0][0].shape[2]
        feed = {"input_ids": np.array([ids], dtype=np.int64),
                "attention_mask": np.ones((1, start + len(ids)), dtype=np.int64)}
        if "position_ids" in self.inputs:
            feed["position_ids"] = np.arange(start, start + len(ids), dtype=np.int64)[None, :]
        for i, (k, v) in enumerate(past):
            feed[f"past_key_values.{i}.key"] = k
            feed[f"past_key_values.{i}.value"] = v
        outputs = self.session.run(None, feed)
        names = [o.name for o in self.session.get_outputs()]
        logits = outputs[names.index("logits")][0, -1].astype(np.float64)
        present = [(outputs[names.index(f"present.{i}.key")], outputs[names.index(f"present.{i}.value")]) for i in range(self.layers)]
        return logits, present

    def _prefill(self, ids: list[int], chunk: int = 512):
        """Reuse the longest common prefix with the cached sequence; returns logits after the last prompt token."""
        common = 0
        for a, b in zip(self.cached_ids, ids):
            if a != b:
                break
            common += 1
        common = min(common, len(ids) - 1)  # always run at least one token to get logits
        if self.past is None or common == 0:
            past, common = self._empty_past(), 0
        else:
            past = [(k[:, :, :common], v[:, :, :common]) for k, v in self.past]
        logits = None
        for s in range(common, len(ids), chunk):
            logits, past = self._run(ids[s:s + chunk], past)
        self.past, self.cached_ids = past, list(ids)
        return logits, common

    @staticmethod
    def _sample(logits, rng, temperature=0.6, top_k=20, top_p=0.95):
        top = np.argpartition(-logits, top_k)[:top_k]
        top = top[np.argsort(-logits[top])]
        scaled = (logits[top] - logits[top[0]]) / temperature
        probs = np.exp(scaled)
        probs /= probs.sum()
        keep = np.searchsorted(np.cumsum(probs), top_p) + 1
        probs = probs[:keep] / probs[:keep].sum()
        return int(top[rng.choice(len(probs), p=probs)])

    def generate(self, prompt_ids: list[int], seed: int, max_new: int, stop_ids: set[int], forced: dict | None = None):
        """Sample up to max_new tokens. forced: {"after_tokens": n, "inside": callable(ids)->bool, "text": str} injects text
        (once) when n generated tokens are still inside an open block (thinking budget). Returns (new_ids, reused_prefix, forced)."""
        rng = np.random.default_rng(seed)
        logits, reused = self._prefill(prompt_ids)
        new, did_force = [], False
        while len(new) < max_new:
            if forced and not did_force and len(new) >= forced["after_tokens"] and forced["inside"](new):
                inject = self.tokenizer.encode(forced["text"])
                new.extend(inject)
                logits, self.past = self._run(inject, self.past)
                self.cached_ids = self.cached_ids + inject
                did_force = True
                continue
            token = self._sample(logits, rng)
            new.append(token)
            if token in stop_ids:
                break
            logits, self.past = self._run([token], self.past)
            self.cached_ids = self.cached_ids + [token]
        return new, reused, did_force
