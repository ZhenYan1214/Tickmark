"""Run a miner's agent on one workbook, isolated from every other task.

The agent sees one file at a time in a fresh directory, so it can never put a mutant next
to its clean twin. It never sees the validator's LLM key: when a proxy is given, the agent
gets a one-time token for it (see llm_proxy.py), revoked when the run ends.
Local runs use a subprocess with a timeout; on a validator the same runner is meant to run
in a container whose only network route is the proxy.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent_runner.py")
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASS_ENV = ("SYSTEMROOT", "PATH", "TEMP", "TMP")          # nothing secret ever passes through


def run_agent(agent_path: str, workbook: str, k: int = 5, timeout: float = 180.0,
              proxy=None) -> tuple[list[dict], str]:
    d = tempfile.mkdtemp(prefix="tm_")
    tok = proxy.issue() if proxy else None
    try:
        local = os.path.join(d, "workbook.xlsx")
        shutil.copy(workbook, local)
        env = {k_: os.environ[k_] for k_ in PASS_ENV if k_ in os.environ}
        env["PYTHONPATH"] = PROJECT_ROOT
        env["TQDM_DISABLE"] = "1"
        if proxy:
            env.update(TICKMARK_LLM_URL=proxy.url, TICKMARK_LLM_KEY=tok, TICKMARK_LLM_MODEL=proxy.model)
        proc = subprocess.run([sys.executable, RUNNER, os.path.abspath(agent_path), local, str(k)],
                              cwd=d, env=env, capture_output=True, text=True, timeout=timeout)
        line = (proc.stdout.strip().splitlines() or ["[]"])[-1]
        try:
            out = json.loads(line)
        except json.JSONDecodeError:
            return [], f"bad output: {proc.stderr[-300:]}"
        if not isinstance(out, list):
            return [], "output is not a list"
        return [f for f in out if isinstance(f, dict)][:k], ""
    except subprocess.TimeoutExpired:
        return [], "timeout"
    finally:
        if tok:
            proxy.revoke(tok)
        shutil.rmtree(d, ignore_errors=True)
