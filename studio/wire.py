"""Version 1 local wire encoding, limits and public errors (stdlib only)."""

import hashlib
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 1_048_576
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,79}\Z")
SECRET_KEY = re.compile(
    r"(^|[_-])(password|passwd|secret|token|api[_-]?key|authorization|private[_-]?key|credential)([_-]|$)",
    re.I,
)
SECRET_TEXT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:Bearer\s+[\w.+/=-]+|gh[pousr]_[\w]{12,}|github_pat_\w+|sk-[\w-]{12,}|AKIA[A-Z0-9]{16})|(?:password|api[_-]?key|access[_-]?token|secret)\s*[:=]\s*[^\s,}]+",
    re.I,
)


class Problem(Exception):
    def __init__(self, path: str, message: str, code: str = "CONTRACT_INVALID"):
        self.path, self.message, self.code = path, message, code
        super().__init__(f"{path}: {message}")

    def public(self):
        return {"code": self.code, "path": self.path, "message": self.message}


def need(ok, path, message, code="CONTRACT_INVALID"):
    if not ok:
        raise Problem(path, message, code)


def canonical(value) -> bytes:
    try:
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode()
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise Problem("$", "invalid JSON value") from exc


def digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def parse(raw):
    need(len(raw) <= LIMIT, "$", "message exceeds byte limit")

    def unique(pairs):
        result = {}
        for k, v in pairs:
            need(k not in result, "$", "duplicate object key")
            result[k] = v
        return result

    try:
        value = json.loads(raw, object_pairs_hook=unique)
        check_tree(value)
        return value
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise Problem("$", "invalid JSON syntax, number or nesting") from exc


def check_tree(value, depth=0):
    need(depth <= 32, "$", "nesting limit exceeded")
    if isinstance(value, dict):
        for k, v in value.items():
            need(
                isinstance(k, str) and len(k) <= 256 and k not in ("__proto__", "constructor", "prototype"),
                "$",
                "invalid key",
            )
            need(
                not SECRET_KEY.search(k) and not SECRET_TEXT.search(k),
                "$",
                "credential-like field rejected",
                "SENSITIVE_DATA",
            )
            check_tree(v, depth + 1)
    elif isinstance(value, list):
        for item in value:
            check_tree(item, depth + 1)
    elif isinstance(value, str):
        value.encode("utf-8")
        need(not SECRET_TEXT.search(value), "$", "credential-like content rejected", "SENSITIVE_DATA")
    elif isinstance(value, float):
        need(math.isfinite(value), "$", "non-finite number")


def safe_path(value, base):
    need(
        isinstance(value, str)
        and len(value) <= 200
        and value.startswith(base + "/")
        and all(re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9._-]*", s) for s in value.split("/")),
        "bindings.path",
        f"expected relative path below {base}/",
    )
    return value
