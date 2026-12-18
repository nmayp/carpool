"""`carpool keepalive`: keep Claude Code's prompt cache alive while you are away, so a long break does not re-save the chat.

    carpool keepalive                      # starts `claude` as usual, through a local relay
    carpool keepalive -- --model opus      # anything after -- goes to claude unchanged

Claude Code saves the conversation to the prompt cache for 1 hour on a Claude subscription. After a longer break the
next message writes the whole conversation again, at the cache-write price. While you are away, this relay resends
Claude Code's last request every 55 minutes with `max_tokens: 0` and streaming off, nothing else changed: the API
reads the cache (0.05x the input price on Claude Opus 5.5), resets its hour and returns no output. When you come
back, the conversation is still cached. The model never sees the resend and nothing reaches the chat.

It stops resending after 4 hours of no requests (a break that long is not worth paying for) and when Claude Code
exits. It only resends when the request asks for 1-hour cache entries: on a 5-minute cache a resend every few minutes
costs about as much as it saves. On an API key Claude Code uses the 5-minute cache, so `carpool
keepalive` asks it for the 1-hour cache (`CLAUDE_CODE_PROMPT_CACHE_TTL=1h`) unless you set that yourself or pass
`--keep-ttl`.

After a break the resends did not bridge (over 4 hours, or the computer slept), the conversation's cache has expired
and the next request writes it all again anyway. Only then, the relay changes one thing: Claude Code asks the API to
keep the thinking of every earlier turn (`clear_thinking_20251015`, keep "all"); the relay asks it to keep the
thinking from that request's turn on, and keeps that same starting turn on every later request, so the cache is
not broken again. The replies, file reads and tool results stay; only old thinking blocks are left out of the
re-write. `--keep-thinking` turns this off.

Otherwise requests and replies pass through unchanged; the relay keeps the last request in memory only and logs
nothing but token counts. At the end it prints how many resends it sent, what they cost, how many breaks they bridged
and how much old thinking was left out.
"""
from __future__ import annotations

import copy
import gzip
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Optional, Sequence

EVERY_S = 55 * 60          # resend this long after the last request (the cache lasts 60 minutes)
STOP_AFTER_S = 4 * 3600    # no resends once nothing has happened for this long
TTL_1H_S = 3600
TICK_S = 20
DEFAULT_UPSTREAM = "https://api.anthropic.com"
TTL_ENV = "CLAUDE_CODE_PROMPT_CACHE_TTL"
CAPTURE_LIMIT = 4 * 1024 * 1024
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "proxy-connection", "te", "trailer",
       "transfer-encoding", "upgrade", "host", "content-length"}
NOT_RESENT = {"content-encoding", "accept-encoding", "idempotency-key", "x-idempotency-key", "x-client-request-id"}
# list price per million input tokens and the cache-write / cache-read multiples of the 1-hour cache
PRICES = {"claude-opus-5-5": (4.0, 2.0, 0.05), "claude-sonnet-5-5": (2.0, 2.0, 0.05), "claude-fable-5-2": (8.0, 2.0, 0.025)}


def wants_1h(body: dict) -> bool:
    """Does this request ask for 1-hour cache entries anywhere?"""
    def walk(x):
        if isinstance(x, dict):
            cc = x.get("cache_control")
            if isinstance(cc, dict) and cc.get("ttl") == "1h":
                return True
            return any(walk(v) for v in x.values())
        if isinstance(x, list):
            return any(walk(v) for v in x)
        return False
    return walk(body)


def usage_of(content_type: str, data: bytes) -> dict:
    """input, cache write, cache read and output tokens of a JSON or streamed Messages reply."""
    u: dict = {}
    text = data.decode("utf-8", "replace")
    if "event-stream" in (content_type or ""):
        for line in text.splitlines():
            if line.startswith("data:"):
                try:
                    e = json.loads(line[5:].strip())
                except ValueError:
                    continue
                if not isinstance(e, dict):
                    continue
                if e.get("type") == "message_start":
                    u.update((e.get("message") or {}).get("usage") or {})
                elif e.get("type") == "message_delta":
                    u.update({k: v for k, v in (e.get("usage") or {}).items() if v is not None})
    else:
        try:
            got = json.loads(text)
            u = got.get("usage") or {} if isinstance(got, dict) else {}
        except ValueError:
            u = {}
    return {"inp": int(u.get("input_tokens") or 0), "cw": int(u.get("cache_creation_input_tokens") or 0),
            "cr": int(u.get("cache_read_input_tokens") or 0), "out": int(u.get("output_tokens") or 0)}


def is_main(body: dict) -> bool:
    """A request worth keeping warm: the conversation's model, not a small side call or a resend."""
    model = str(body.get("model") or "")
    return bool(model) and "haiku" not in model and body.get("max_tokens") != 0 and bool(body.get("messages"))


# --- dropping old thinking when the cache has gone cold anyway -----------------------------------------------------
CLEAR_THINKING = "clear_thinking_20251015"   # the API's own edit; Claude Code sends it with keep "all"
THINK_BLOCKS = ("thinking", "redacted_thinking")
COLD_FACTOR, COLD_MARGIN_S = 1.1, 60       # cold only well past the cache's lifetime


def ttl_of(body: dict) -> float:
    return TTL_1H_S if wants_1h(body) else 300.0


def turn_starts(messages: list) -> list:
    """Indexes of the user messages that start a turn, by the API's rule: a user message holding only tool results
    continues the turn, any other user message starts a new one."""
    out = []
    for i, m in enumerate(messages):
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        c = m.get("content")
        if isinstance(c, list) and c and all(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            continue
        out.append(i)
    return out


def _has_thinking(messages: list) -> bool:
    for m in messages:
        c = m.get("content") if isinstance(m, dict) and m.get("role") == "assistant" else None
        if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") in THINK_BLOCKS for b in c):
            return True
    return False


def _digest(message) -> str:
    """The same for a message whether its content is a string or a list of text blocks, and with or without cache
    marks (Claude Code moves those between requests)."""
    def norm(x):
        if isinstance(x, dict):
            return {k: norm(v) for k, v in x.items() if k != "cache_control"}
        if isinstance(x, list):
            return [norm(v) for v in x]
        return x
    m = dict(message) if isinstance(message, dict) else {"content": message}
    if isinstance(m.get("content"), str):
        m["content"] = [{"type": "text", "text": m["content"]}]
    return hashlib.sha256(json.dumps(norm(m), sort_keys=True).encode()).hexdigest()[:24]


def _clear_edit(body: dict) -> Optional[dict]:
    cm = body.get("context_management")
    if isinstance(cm, dict):
        for e in cm.get("edits") or []:
            if isinstance(e, dict) and e.get("type") == CLEAR_THINKING:
                return e
    return None


def applied_cleared(content_type: str, data: bytes) -> int:
    """Input tokens the API reports it cleared with the thinking edit, in a JSON or streamed reply."""
    total = 0

    def walk(x):
        nonlocal total
        if isinstance(x, dict):
            cm = x.get("context_management")
            if isinstance(cm, dict):
                for e in cm.get("applied_edits") or []:
                    if isinstance(e, dict) and e.get("type") == CLEAR_THINKING:
                        total += int(e.get("cleared_input_tokens") or 0)
            for k, v in x.items():
                if k != "context_management":
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    text = data.decode("utf-8", "replace")
    lines = [l[5:].strip() for l in text.splitlines() if l.startswith("data:")] if "event-stream" in (
        content_type or "") else [text]
    for line in lines:
        try:
            walk(json.loads(line))
        except ValueError:
            pass
    return total


class ThinkingDrop:
    """After a break long enough that the conversation's cache entries have expired, the next request writes the
    whole conversation again anyway. At that moment the old turns' thinking can be left out for free: Claude Code
    asks the API to keep all of it (`clear_thinking_20251015`, keep "all"); this asks it to keep only the turns
    from that request on. Every later request keeps the same starting turn, so the cache prefix stays the same and
    nothing extra is written. Until such a break, and for requests without that edit, nothing is changed."""

    def __init__(self):
        self.lock = threading.Lock()
        self.seen: dict = {}       # (conversation, model) -> (start of its last answered request, cache lifetime)
        self.start: dict = {}      # conversation -> (turn number the kept thinking starts at, digest of that message)
        self.pending: set = set()  # conversations whose first request after a drop has not been answered yet
        self.stats = {"drops": 0, "tokens_cleared": 0, "ttl": 0.0}

    def prepare(self, body: Optional[dict], now: float) -> Optional[dict]:
        """The body to send instead, or None to send Claude Code's own unchanged."""
        if not isinstance(body, dict) or not is_main(body):
            return None
        edit = _clear_edit(body)
        msgs = body.get("messages") or []
        starts = turn_starts(msgs)
        if edit is None or edit.get("keep") != "all" or not starts:
            return None
        key, model, n = _digest(msgs[0]), str(body.get("model")), len(starts)
        with self.lock:
            kept = self.start.get(key)
            if kept and (kept[0] > n or _digest(msgs[starts[kept[0] - 1]]) != kept[1]):
                kept = None  # the conversation was cut or rewritten (compacted, rewound): start over
                self.start.pop(key, None)
            prev = self.seen.get((key, model))
            cold = prev is not None and now - prev[0] > COLD_FACTOR * prev[1] + COLD_MARGIN_S
            since = starts[kept[0] - 1] if kept else 0
            if cold and (kept is None or kept[0] < n) and _has_thinking(msgs[since:starts[-1]]):
                kept = (n, _digest(msgs[starts[-1]]))
                self.start[key] = kept
                self.stats["drops"] += 1
                self.pending.add(key)
            if kept is None:
                return None
        new = copy.deepcopy(body)
        _clear_edit(new)["keep"] = {"type": "thinking_turns", "value": n - kept[0] + 1}
        return new

    def answered(self, body: Optional[dict], started: float, status: int, cleared: int = 0) -> None:
        """A request was answered: its start time refreshes the cache's lifetime (only a 200 is trusted to)."""
        if status != 200 or not isinstance(body, dict) or not is_main(body) or not body.get("messages"):
            return
        key = _digest(body["messages"][0])
        with self.lock:
            self.seen[(key, str(body.get("model")))] = (started, ttl_of(body))
            if key in self.pending:
                self.pending.discard(key)
                self.stats["tokens_cleared"] += cleared
                self.stats["ttl"] = ttl_of(body)

    def summary(self, model: str = "") -> str:
        s = self.stats
        line = (f"thinking: {s['drops']} restart(s) after a long break left out old thinking "
                f"({s['tokens_cleared']:,} tokens the API did not write again)")
        price = PRICES.get(model)
        if price and s["tokens_cleared"]:
            write = price[1] if s["ttl"] >= TTL_1H_S else 1.25
            line += f". Hypothetical rewrite at the last model's price ${s['tokens_cleared'] * write * price[0] / 1e6:.2f}"
        return line


class KeepAlive:
    """When to resend and what. `send(path, headers, body_bytes) -> (status, usage)`; `clock()` in seconds."""

    def __init__(self, send: Callable, clock: Callable[[], float] = time.monotonic, every_s: float = EVERY_S,
                 stop_after_s: float = STOP_AFTER_S, drop: Optional["ThinkingDrop"] = None):
        self.send, self.clock, self.every_s, self.stop_after_s = send, clock, every_s, stop_after_s
        self.drop = drop  # told about each resend, which keeps the conversation's cache alive too
        self.lock = threading.Lock()
        self.last: Optional[tuple] = None   # (path, headers, body dict, context tokens) of the last main request
        self.last_activity = clock()
        self.next_ping: Optional[float] = None
        self.pinged_since_last = 0
        self.last_resend_read = 0
        self.prev_context = 0
        self.resend_usd = self.avoided_usd = 0.0
        self.priced = True
        self.stats = {"resends": 0, "resend_tokens_read": 0, "resends_refused": 0, "breaks_bridged": 0,
                      "tokens_kept": 0, "tokens_at_breaks": 0, "model": ""}

    def request(self, path: str, headers: dict, body: Optional[dict]) -> tuple:
        """Every Messages request counts as activity. Returns (when it started, time since the one before)."""
        with self.lock:
            now = self.clock()
            gap = now - self.last_activity
            self.last_activity = now
            return now, gap

    def response(self, started: tuple, path: str, headers: dict, body: Optional[dict], status: int,
                 usage: dict) -> None:
        """Remember a successful main request; count a break the resends bridged. The cache's hour runs from when
        the request started, so the next resend is timed from then, not from the end of a long reply."""
        if body is None or status != 200 or not is_main(body):
            return
        start, gap = started
        with self.lock:
            context = usage["inp"] + usage["cw"] + usage["cr"]
            # After more than an hour, anything still cached was kept by the resends: credit what this request read,
            # up to what the last resend read. Claude Code can change the end of its own request between turns, so
            # part of the chat may be written again anyway; that part is not credited.
            kept = min(usage["cr"], self.last_resend_read)
            if self.pinged_since_last and gap > TTL_1H_S and kept > 0:
                self.stats["breaks_bridged"] += 1
                self.stats["tokens_kept"] += kept
                self.stats["tokens_at_breaks"] += self.prev_context
                price = PRICES.get(str(body.get("model")))
                if price and self.stats["model"] == body.get("model"):
                    self.avoided_usd += kept * (price[1] - price[2]) * price[0] / 1e6
                else:
                    self.priced = False
            self.prev_context = context
            self.pinged_since_last = 0
            self.stats["model"] = str(body.get("model") or "")
            self.last = (path, dict(headers), copy.deepcopy(body), context) if wants_1h(body) else None
            self.next_ping = start + self.every_s if self.last else None

    def tick(self) -> bool:
        """Resend if it is time. Returns True if a resend was sent."""
        with self.lock:
            now = self.clock()
            if self.last is None or self.next_ping is None or now < self.next_ping:
                return False
            if self.stop_after_s <= 0 or now - self.last_activity > self.stop_after_s:
                self.next_ping = None
                return False
            path, headers, body, _ = self.last
            self.next_ping = now + self.every_s
            sent_at = now
        b = copy.deepcopy(body)
        b["max_tokens"] = 0
        b["stream"] = False
        h = {k: v for k, v in headers.items() if k.lower() not in NOT_RESENT}
        h["content-type"] = "application/json"
        status, usage = self.send(path, h, json.dumps(b).encode())
        with self.lock:
            if status == 200:
                self.stats["resends"] += 1
                self.stats["resend_tokens_read"] += usage["cr"]
                price = PRICES.get(str(body.get("model")))
                if price and any(usage.values()) and not usage.get("out"):
                    # A resend can miss. Price all writes as 1h, including any shorter entries.
                    self.resend_usd += (usage.get("inp", 0) + usage.get("cw", 0) * price[1]
                                        + usage["cr"] * price[2]) * price[0] / 1e6
                else:
                    self.priced = False
                self.last_resend_read = usage["cr"]
                self.pinged_since_last += 1
                if self.drop is not None:
                    self.drop.answered(body, sent_at, 200)
            else:  # the API refused this resend: do not try it again
                self.stats["resends_refused"] += 1
                self.last, self.next_ping = None, None
        return status == 200

    def summary(self) -> str:
        s = self.stats
        line = (f"keepalive: {s['resends']} resend(s), {s['resend_tokens_read']:,} cached tokens read by them; "
                f"{s['breaks_bridged']} break(s) over an hour came back to a warm cache ({s['tokens_kept']:,} of "
                f"{s['tokens_at_breaks']:,} tokens not written again)")
        if s["resends"] and self.priced:
            line += (f". Estimated resend cost ${self.resend_usd:.4f}, possible avoided rewrites "
                     f"${self.avoided_usd:.4f}, net ${self.avoided_usd - self.resend_usd:.4f} "
                     "(1h list prices, no control run)")
        elif s["resends"]:
            line += ". Resend cost or avoided writes unknown"
        if s["resends_refused"]:
            line += f"; {s['resends_refused']} resend(s) refused by the API, so it stopped resending"
        return line


class Relay:
    """Local HTTP relay in front of the Messages API: forwards everything unchanged, streaming, and feeds KeepAlive."""

    def __init__(self, upstream: str, clock: Callable[[], float] = time.monotonic, every_s: float = EVERY_S,
                 stop_after_s: float = STOP_AFTER_S, timeout: float = 600, drop_thinking: bool = True):
        self.upstream = upstream.rstrip("/")
        self.timeout = timeout
        self.drop = ThinkingDrop() if drop_thinking else None
        self.keep = KeepAlive(self._send, clock, every_s, stop_after_s, drop=self.drop)
        relay = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _any(self):
                n = int(self.headers.get("content-length") or 0)
                raw = self.rfile.read(n) if n else None
                headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
                body = None
                messages = self.command == "POST" and self.path.split("?")[0].endswith("/v1/messages")
                if messages and raw:
                    try:
                        plain = gzip.decompress(raw) if self.headers.get("content-encoding") == "gzip" else raw
                        got = json.loads(plain)
                        body = got if isinstance(got, dict) else None
                    except (OSError, ValueError):
                        body = None
                if body is not None and relay.drop is not None:
                    changed = relay.drop.prepare(body, relay.keep.clock())
                    if changed is not None:  # sent as plain JSON; what is resent later is this body too
                        body, raw = changed, json.dumps(changed).encode()
                        headers = {k: v for k, v in headers.items() if k.lower() != "content-encoding"}
                started = relay.keep.request(self.path, headers, body) if messages else None
                captured = bytearray()
                try:
                    resp = relay._open(self.command, self.path, headers, raw)
                except OSError as e:
                    msg = json.dumps({"type": "error", "error": {"type": "api_error",
                                                                 "message": f"carpool keepalive: {e}"}}).encode()
                    self.send_response(502)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(msg)))
                    self.end_headers()
                    self.wfile.write(msg)
                    return
                with resp:
                    status = resp.status if hasattr(resp, "status") else resp.code
                    self.send_response(status)
                    for k, v in resp.headers.items():
                        if k.lower() not in HOP:
                            self.send_header(k, v)
                    self.send_header("transfer-encoding", "chunked")
                    self.end_headers()
                    while True:
                        chunk = resp.read1(65536) if hasattr(resp, "read1") else resp.read(65536)
                        if not chunk:
                            break
                        if messages and len(captured) < CAPTURE_LIMIT:
                            captured.extend(chunk)
                        self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                        self.wfile.flush()
                    ctype = resp.headers.get("content-type", "")
                    try:  # record the reply before the last chunk, so the client's next request comes after it
                        if messages:
                            relay.keep.response(started, self.path, headers, body, status,
                                                usage_of(ctype, bytes(captured)))
                            if relay.drop is not None and started is not None:
                                relay.drop.answered(body, started[0], status, applied_cleared(ctype, bytes(captured)))
                    finally:
                        self.wfile.write(b"0\r\n\r\n")

            do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _any

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self._stop = threading.Event()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def _open(self, method, path, headers, raw):
        req = urllib.request.Request(self.upstream + path, data=raw, method=method,
                                     headers={**headers, "accept-encoding": "identity"})
        try:
            return urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as e:  # a 4xx/5xx reply is still a reply: pass it on
            return e

    def _send(self, path, headers, data):
        try:
            with self._open("POST", path, headers, data) as r:
                status = r.status if hasattr(r, "status") else r.code
                return status, usage_of(r.headers.get("content-type", ""), r.read())
        except OSError:
            return 0, {"inp": 0, "cw": 0, "cr": 0, "out": 0}

    def start(self, tick_s: float = TICK_S) -> "Relay":
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

        def loop():
            while not self._stop.wait(tick_s):
                self.keep.tick()
        threading.Thread(target=loop, daemon=True).start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self.server.shutdown()
        self.server.server_close()

    def summary(self) -> str:
        lines = [self.keep.summary()]
        if self.drop is not None:
            lines.append(self.drop.summary(self.keep.stats["model"]))
        return "\n".join(lines)


def child_env(relay_url: str, keep_ttl: bool, env=None) -> dict:
    env = dict(os.environ if env is None else env)
    env["ANTHROPIC_BASE_URL"] = relay_url
    no_proxy = [x for x in (env.get("NO_PROXY") or env.get("no_proxy") or "").split(",") if x]
    env["NO_PROXY"] = env["no_proxy"] = ",".join(["127.0.0.1", "localhost"] + no_proxy)
    if not keep_ttl:
        env.pop("FORCE_PROMPT_CACHING_5M", None)  # it would turn the 1-hour cache off
        env.setdefault(TTL_ENV, "1h")              # a value you set yourself is kept
    return env


def run(claude: Sequence[str], extra: Sequence[str] = (), upstream: Optional[str] = None, keep_ttl: bool = False,
        every_s: float = EVERY_S, stop_after_s: float = STOP_AFTER_S, out=None, drop_thinking: bool = True,
        env=None) -> int:
    """Start the relay, run Claude Code through it, stop when it exits, print the summary (to stderr by default).
    `env` is the session's environment (default: this process's), as `automatic.launch` builds it."""
    out = out or sys.stderr
    if stop_after_s > 0:
        print("Carpool relay is active. Idle resends can send the last request to the provider again "
              "and incur charges. Start without --keepalive (carpool code) to avoid them.", file=out)
    upstream = upstream or os.environ.get("ANTHROPIC_BASE_URL") or DEFAULT_UPSTREAM
    relay = Relay(upstream, every_s=every_s, stop_after_s=stop_after_s, drop_thinking=drop_thinking).start()
    try:
        if not keep_ttl:  # user settings outrank the environment: keep an installed 5-minute setting out
            from .code import pin_cache
            extra = pin_cache(extra, "0")
        code = subprocess.call([*claude, *extra], env=child_env(relay.url, keep_ttl, env))
    except KeyboardInterrupt:
        code = 130
    finally:
        relay.stop()
    print(relay.summary(), file=out)
    return code
