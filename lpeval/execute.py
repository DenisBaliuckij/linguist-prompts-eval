"""Run one evaluator as a subprocess under the JSON contract (docs/CONTRACT.md)."""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List

import lpeval_common

from .manifest import Manifest

STATUSES = ("ok", "fail", "skip", "error")
LIB_DIR = os.path.dirname(os.path.dirname(os.path.abspath(lpeval_common.__file__)))


@dataclass
class Result:
    name: str
    status: str
    summary: str = ""
    outputs: Dict[str, Any] = field(default_factory=dict)
    metrics: Dict[str, float] = field(default_factory=dict)
    findings: List[dict] = field(default_factory=list)
    log: str = ""
    seconds: float = 0.0

    def to_dict(self) -> dict:
        return {"status": self.status, "summary": self.summary, "outputs": self.outputs,
                "metrics": self.metrics, "findings": self.findings, "seconds": round(self.seconds, 2)}


def _slug(s: str) -> str:
    return re.sub(r"[^\w.-]+", "_", s, flags=re.UNICODE).strip("_") or "prompt"


def _command(m: Manifest) -> List[str]:
    cmd = list(m.command)
    if cmd and cmd[0] in ("python", "python3"):
        cmd[0] = sys.executable  # the runner's interpreter, so evaluators see the same Python everywhere
    return cmd


def _kill(proc: subprocess.Popen) -> None:
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except (ProcessLookupError, PermissionError, OSError):
        pass


def run_one(m: Manifest, prompt: dict, inputs: dict, workroot: str, config: dict,
            run_tag: str = "") -> Result:
    """Run evaluator `m` on `prompt` with `inputs` (its consumed keys). Never raises."""
    t0 = time.time()
    missing_env = [v for v in m.requires_env if not os.environ.get(v)]
    if missing_env:
        return Result(m.name, "skip", f"{', '.join(missing_env)} not set")
    missing = [k for k in m.consumes if k not in inputs]
    if missing:
        return Result(m.name, "skip", f"missing input {', '.join(missing)}")
    workdir = os.path.join(os.path.abspath(workroot), _slug(prompt.get("name", "prompt")),
                           m.name + (f"-{run_tag}" if run_tag else ""))
    os.makedirs(workdir, exist_ok=True)
    payload = json.dumps({"prompt": prompt, "inputs": {k: inputs[k] for k in m.consumes},
                          "workdir": workdir, "config": config}, ensure_ascii=False)
    env = dict(os.environ)
    env["PYTHONPATH"] = LIB_DIR + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    try:
        proc = subprocess.Popen(_command(m), cwd=m.path, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=env, start_new_session=(os.name == "posix"))
    except OSError as e:
        return Result(m.name, "error", f"cannot start {m.command[0]}: {e}", seconds=time.time() - t0)
    try:
        out, err = proc.communicate(payload.encode("utf-8"), timeout=m.timeout)
    except subprocess.TimeoutExpired:
        _kill(proc)
        out, err = proc.communicate()
        return Result(m.name, "error", f"timeout after {m.timeout}s",
                      log=err.decode("utf-8", "replace"), seconds=time.time() - t0)
    log = err.decode("utf-8", "replace")
    secs = time.time() - t0
    if proc.returncode != 0:
        tail = [ln for ln in log.splitlines() if ln.strip()][-1:] or [""]
        return Result(m.name, "error", f"exit {proc.returncode}: {tail[0][:200]}".rstrip(": "), log=log, seconds=secs)
    text = out.decode("utf-8", "replace").strip()
    try:
        data = json.loads(text)
    except ValueError:
        return Result(m.name, "error", "stdout is not one JSON object (print logs to stderr)", log=log, seconds=secs)
    if not isinstance(data, dict) or data.get("status") not in STATUSES:
        return Result(m.name, "error", f"invalid status {data.get('status') if isinstance(data, dict) else data!r}",
                      log=log, seconds=secs)
    outputs = data.get("outputs") or {}
    for k, v in list(outputs.items()):
        if isinstance(v, str) and v and not os.path.isabs(v) and os.path.exists(os.path.join(workdir, v)):
            outputs[k] = os.path.join(workdir, v)
    metrics = {k: v for k, v in (data.get("metrics") or {}).items()
               if isinstance(v, (int, float)) and not isinstance(v, bool)}
    findings = [f for f in (data.get("findings") or []) if isinstance(f, dict) and f.get("text")]
    return Result(m.name, data["status"], str(data.get("summary", ""))[:500], outputs, metrics, findings, log, secs)
