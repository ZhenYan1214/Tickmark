"""Commitment format and safe agent download.

A miner's on-chain commitment is one string:  "<https URL of a single-file agent>#<sha256 hex>".
The validator downloads over https only, caps the size, verifies the hash and caches by hash,
so a miner can never swap the code behind a commitment: a different file is a different sha,
which needs a new commitment, which gets a new (later) commit block.
"""
from __future__ import annotations

import hashlib
import os
import re
import urllib.error
import urllib.request

MAX_AGENT_BYTES = 200 * 1024
TIMEOUT_S = 15.0
MAX_COMMIT_BYTES = 512            # Commitments pallet: Raw<=128 bytes, BigRaw <= 512
SHA_RE = re.compile(r"^[0-9a-f]{64}$")


class AgentRejected(Exception):
    """The commitment or the file behind it is unusable; the message says why."""


def make_commitment(url: str, sha256: str) -> str:
    data = f"{url}#{sha256}"
    if not url.startswith("https://"):
        raise AgentRejected("agent URL must be https://")
    if "#" in url:
        raise AgentRejected("agent URL must not contain '#'")
    if not SHA_RE.match(sha256):
        raise AgentRejected("sha256 must be 64 lowercase hex characters")
    if len(data.encode()) > MAX_COMMIT_BYTES:
        raise AgentRejected(f"commitment is {len(data.encode())} bytes, limit {MAX_COMMIT_BYTES}")
    return data


def parse_commitment(data: str) -> tuple[str, str]:
    url, sep, sha = data.strip().rpartition("#")
    if not sep or not url:
        raise AgentRejected("commitment is not '<url>#<sha256>'")
    sha = sha.lower()
    if not SHA_RE.match(sha):
        raise AgentRejected("commitment hash is not a sha256 hex digest")
    return url, sha


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: str) -> str:
    with open(path, "rb") as f:
        return sha256_bytes(f.read())


class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise AgentRejected(f"redirect to non-https URL refused: {newurl[:80]}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_HttpsOnlyRedirect)


def _read_capped(resp) -> bytes:
    data = resp.read(MAX_AGENT_BYTES + 1)
    if len(data) > MAX_AGENT_BYTES:
        raise AgentRejected(f"agent larger than {MAX_AGENT_BYTES} bytes")
    return data


def download(url: str, allow_file: bool = False) -> bytes:
    """https only. `allow_file` exists for the test suite alone; no CLI flag sets it."""
    if url.startswith("file://") and allow_file:
        with urllib.request.urlopen(url, timeout=TIMEOUT_S) as resp:     # noqa: S310 (tests only)
            return _read_capped(resp)
    if not url.startswith("https://"):
        raise AgentRejected("agent URL must be https://")
    req = urllib.request.Request(url, headers={"User-Agent": "tickmark-validator/0.1"})
    try:
        with _opener.open(req, timeout=TIMEOUT_S) as resp:
            n = resp.headers.get("Content-Length")
            if n and n.isdigit() and int(n) > MAX_AGENT_BYTES:
                raise AgentRejected(f"agent larger than {MAX_AGENT_BYTES} bytes")
            return _read_capped(resp)
    except AgentRejected:
        raise
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise AgentRejected(f"download failed: {type(e).__name__}: {str(e)[:120]}") from None


def fetch_agent(data: str, cache_dir: str, allow_file: bool = False) -> tuple[str, str]:
    """Commitment string -> (local path, sha256). Cached by hash; raises AgentRejected."""
    url, sha = parse_commitment(data)
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, f"{sha}.py")
    if os.path.exists(path) and sha256_file(path) == sha:
        return path, sha
    body = download(url, allow_file=allow_file)
    got = sha256_bytes(body)
    if got != sha:
        raise AgentRejected(f"sha256 mismatch: committed {sha[:12]}…, served {got[:12]}…")
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(body)
    os.replace(tmp, path)
    return path, sha
