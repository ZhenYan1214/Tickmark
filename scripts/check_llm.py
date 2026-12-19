"""Check that the LLM in .env answers through the validator proxy. Sends one short request.

    python scripts/check_llm.py
"""
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tickmark.llm_proxy import LLMProxy, provider  # noqa: E402


def main():
    proxy = LLMProxy.from_env(budget=20_000)
    if proxy is None:
        raise SystemExit("No LLM configured: copy .env.example to .env and fill it in.")
    with proxy:
        tok = proxy.issue()
        body = json.dumps({"messages": [{"role": "user", "content": "Reply with the single word: ready"}],
                           "max_tokens": 50}).encode()
        req = urllib.request.Request(proxy.url, body, {"Content-Type": "application/json",
                                                        "Authorization": f"Bearer {tok}"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                out = json.loads(r.read())
        except urllib.error.HTTPError as e:
            hint = ""
            if provider() == "anthropic" and not os.environ.get("ANTHROPIC_API_KEY"):
                hint = "\nANTHROPIC_API_KEY is empty in .env: paste your key there (or sign in with `ant auth login`)."
            raise SystemExit(f"FAILED ({e.code}): {e.read().decode()[:300]}{hint}")
    text = out["choices"][0]["message"]["content"].strip()
    print(f"OK  provider={provider()}  model={out.get('model')}  reply={text!r}  "
          f"tokens={out['usage']['total_tokens']}")


if __name__ == "__main__":
    main()
