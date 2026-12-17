"""Validator-side LLM proxy: the only network a miner's agent may use.

Why: if the sandbox handed agents the validator's API key, any miner could exfiltrate it.
Instead each agent run gets a one-time token for this local proxy, with a token budget.
The proxy forwards to the real OpenAI-compatible endpoint (e.g. Chutes, SN64) with the
real key, counts tokens, and refuses once the run's budget is spent. Its ledger is also
the validator's cost record.
"""
from __future__ import annotations

import json
import secrets
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_BUDGET = 12_000


class LLMProxy:
    def __init__(self, upstream_url: str, upstream_key: str, model: str, budget: int = DEFAULT_BUDGET,
                 transport=None):
        self.upstream_url, self.upstream_key, self.model, self.budget = upstream_url, upstream_key, model, budget
        self.transport = transport or self._http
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
        fwd = {"model": self.model, "messages": msgs, "temperature": req.get("temperature", 0),
               "max_tokens": min(int(req.get("max_tokens") or 2000), max(1, left - prompt_est))}
        try:
            out = self.transport(fwd)
        except Exception as e:                       # upstream failure: report, charge nothing
            return 502, {"error": f"upstream: {type(e).__name__}"}
        used = int((out.get("usage") or {}).get("total_tokens") or prompt_est + len(json.dumps(out)) // 4)
        with self.lock:
            if tok in self.tokens:
                self.tokens[tok] -= used
            self.ledger.append({"tokens": used})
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
