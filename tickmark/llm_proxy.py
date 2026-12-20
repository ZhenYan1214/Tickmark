"""Validator-side LLM proxy: the only network a miner's agent may use.

Why: if the sandbox handed agents the validator's API key, any miner could exfiltrate it.
Instead each agent run gets a one-time token for this local proxy, with a token budget.
The proxy forwards to the real OpenAI-compatible endpoint (e.g. Chutes, SN64) with the
real key, counts tokens, and refuses once the run's budget is spent. Its ledger is also
the validator's cost record.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_BUDGET = 12_000
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"


def load_env(path: str | None = None) -> None:
    """Read KEY=VALUE lines from the repo's .env into os.environ (values already set win).
    The sandbox passes agents only a fixed whitelist of variables, so keys loaded here never
    reach miner code."""
    path = path or os.path.join(ROOT, ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and v:
                os.environ.setdefault(k, v)


def provider() -> str | None:
    """Which upstream the validator's proxy forwards to: "anthropic", "openai" or None."""
    load_env()
    p = (os.environ.get("TICKMARK_LLM_PROVIDER") or "").strip().lower()
    if p == "anthropic" or (not p and os.environ.get("ANTHROPIC_API_KEY")):
        return "anthropic"
    if os.environ.get("TICKMARK_LLM_URL") and os.environ.get("TICKMARK_LLM_KEY"):
        return "openai"
    return None


def llm_configured() -> bool:
    return provider() is not None


def anthropic_transport(model: str, effort: str = "medium"):
    """Forward the proxy's chat-format requests to Claude with the official Anthropic SDK and
    answer in the same chat format, so miner agents keep one protocol whatever the upstream.
    Credentials: ANTHROPIC_API_KEY, or an `ant auth login` profile."""
    import anthropic
    client = anthropic.Anthropic()

    def send(payload: dict) -> dict:
        system = "\n\n".join(str(m.get("content", "")) for m in payload["messages"] if m.get("role") == "system")
        msgs = [{"role": m["role"], "content": str(m.get("content", ""))}
                for m in payload["messages"] if m.get("role") in ("user", "assistant")]
        kwargs = dict(model=model, max_tokens=int(payload["max_tokens"]), messages=msgs,
                      output_config={"effort": effort},
                      betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        if system:
            kwargs["system"] = system
        r = client.beta.messages.create(**kwargs)
        text = "" if r.stop_reason == "refusal" else "".join(b.text for b in r.content if b.type == "text")
        used = r.usage.input_tokens + r.usage.output_tokens
        return {"model": r.model, "choices": [{"index": 0, "finish_reason": r.stop_reason,
                                               "message": {"role": "assistant", "content": text}}],
                "usage": {"prompt_tokens": r.usage.input_tokens, "completion_tokens": r.usage.output_tokens,
                          "total_tokens": used}}
    return send


class LLMProxy:
    def __init__(self, upstream_url: str, upstream_key: str, model: str, budget: int = DEFAULT_BUDGET,
                 transport=None, min_output: int = 0):
        self.upstream_url, self.upstream_key, self.model, self.budget = upstream_url, upstream_key, model, budget
        self.transport = transport or self._http
        self.min_output = min_output          # models that always think need room beyond the visible answer
        self.tokens: dict[str, int] = {}          # run token -> tokens left
        self.ledger: list[dict] = []
        self.lock = threading.Lock()
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                auth = self.headers.get("Authorization", "")
                tok = auth.removeprefix("Bearer ").strip()
                n = int(self.headers.get("Content-Length", "0") or 0)
                body = self.rfile.read(n)
                code, payload = proxy.handle(tok, body)
                data = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1/chat/completions"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @classmethod
    def from_env(cls, budget: int = DEFAULT_BUDGET):
        """The proxy the .env / environment describes, or None when no LLM is configured.
        TICKMARK_LLM_PROVIDER=anthropic (default when ANTHROPIC_API_KEY is set) uses Claude through
        the Anthropic SDK; otherwise TICKMARK_LLM_URL / TICKMARK_LLM_KEY name an OpenAI-compatible
        endpoint."""
        p = provider()
        if p == "anthropic":
            model = os.environ.get("TICKMARK_LLM_MODEL") or DEFAULT_CLAUDE_MODEL
            effort = os.environ.get("TICKMARK_LLM_EFFORT") or "medium"
            return cls("anthropic", "", model, budget=budget, transport=anthropic_transport(model, effort),
                       min_output=8000)
        if p == "openai":
            return cls(os.environ["TICKMARK_LLM_URL"], os.environ["TICKMARK_LLM_KEY"],
                       os.environ.get("TICKMARK_LLM_MODEL", ""), budget=budget)
        return None

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()

    def issue(self) -> str:
        tok = secrets.token_urlsafe(24)
        with self.lock:
            self.tokens[tok] = self.budget
        return tok

    def revoke(self, tok: str) -> int:
        with self.lock:
            return self.budget - self.tokens.pop(tok, self.budget)

    def handle(self, tok: str, body: bytes) -> tuple[int, dict]:
        with self.lock:
            left = self.tokens.get(tok)
        if left is None:
            return 401, {"error": "unknown or revoked run token"}
        if left <= 0:
            return 429, {"error": "token budget for this run is spent"}
        try:
            req = json.loads(body or b"{}")
        except json.JSONDecodeError:
            return 400, {"error": "bad json"}
        msgs = req.get("messages")
        if not isinstance(msgs, list):
            return 400, {"error": "messages required"}
        prompt_est = sum(len(str(m.get("content", ""))) for m in msgs if isinstance(m, dict)) // 4
        if prompt_est > left:
            return 429, {"error": f"prompt (~{prompt_est} tokens) exceeds remaining budget {left}"}
        want = max(int(req.get("max_tokens") or 2000), self.min_output)
        fwd = {"model": self.model, "messages": msgs, "temperature": req.get("temperature", 0),
               "max_tokens": min(want, max(1, left - prompt_est))}
        try:
            out = self.transport(fwd)
        except Exception as e:                       # upstream failure: report, charge nothing
            return 502, {"error": f"upstream: {type(e).__name__}"}
        usage = out.get("usage") or {}
        used = int(usage.get("total_tokens") or prompt_est + len(json.dumps(out)) // 4)
        with self.lock:
            if tok in self.tokens:
                self.tokens[tok] -= used
            self.ledger.append({"tokens": used, "input": int(usage.get("prompt_tokens") or 0),
                                "output": int(usage.get("completion_tokens") or 0)})
        return 200, out

    def _http(self, payload: dict) -> dict:
        req = urllib.request.Request(self.upstream_url, json.dumps(payload).encode(),
                                     {"Content-Type": "application/json",
                                      "Authorization": f"Bearer {self.upstream_key}"})
        with urllib.request.urlopen(req, timeout=150) as r:
            return json.loads(r.read())

    @property
    def total_tokens(self) -> int:
        return sum(e["tokens"] for e in self.ledger)

    def usage_summary(self) -> dict:
        """Calls and input/output tokens so far, for measuring real cost per round."""
        return {"calls": len(self.ledger), "input": sum(e.get("input", 0) for e in self.ledger),
                "output": sum(e.get("output", 0) for e in self.ledger)}
