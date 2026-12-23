"""Helpers for Python evaluator scripts: read the runner's JSON from stdin, print the answer to stdout."""
from __future__ import annotations

import json
import os
import sys


def read_input() -> dict:
    return json.load(sys.stdin)


def emit(status, outputs=None, metrics=None, findings=None, summary=""):
    """Print the contract object and exit 0. Logs belong on stderr."""
    sys.stdout.write(json.dumps({"status": status, "outputs": outputs or {}, "metrics": metrics or {},
                                 "findings": findings or [], "summary": summary}, ensure_ascii=False))
    sys.stdout.flush()
    sys.exit(0)


def read_text(path: str) -> str:
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def write_json(workdir: str, name: str, obj) -> str:
    """Write obj to workdir/name and return the relative name (the runner makes it absolute)."""
    with open(os.path.join(workdir, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    return name


def prompts_repo(prompt_path: str) -> str:
    """LP_PROMPTS_REPO, else the nearest ancestor of the prompt file that has a languages/ folder."""
    env = os.environ.get("LP_PROMPTS_REPO", "")
    if env:
        return env
    d = os.path.dirname(os.path.abspath(prompt_path))
    while True:
        if os.path.isdir(os.path.join(d, "languages")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return os.path.dirname(os.path.abspath(prompt_path))
        d = parent
