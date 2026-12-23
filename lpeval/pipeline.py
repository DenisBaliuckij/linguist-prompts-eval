"""Evaluate one prompt: classify, select, order, execute (with best-of-N chains)."""
from __future__ import annotations

import json
import os
import re
from typing import Dict, List

from .execute import Result, run_one
from .manifest import Manifest
from .plan import downstream, order, select

CLASSIFY = "classify"
FENCE = re.compile(r"```[A-Za-z0-9_+.-]*[ \t]*\n(.*?)```", re.DOTALL)


def read_prompt(path: str) -> dict:
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    return {"path": os.path.abspath(path), "name": os.path.basename(path), "text": text}


def _user_inputs(artifacts: Dict[str, str], workroot: str, prompt_name: str) -> Dict[str, str]:
    """--artifact KIND=FILE -> artifact.KIND (absolute path). A user lemmatizer also gets
    artifact.code_blocks (its fenced blocks, or the whole file as one block), as the model output would."""
    vals = {}
    for kind, path in artifacts.items():
        vals["artifact." + kind] = os.path.abspath(path)
    if "lemmatizer" in artifacts:
        text = open(artifacts["lemmatizer"], encoding="utf-8", errors="replace").read()
        blocks = [b.strip() for b in FENCE.findall(text) if b.strip()] or [text.strip()]
        d = os.path.join(os.path.abspath(workroot), "_user_artifacts", re.sub(r"[^\w.-]+", "_", prompt_name))
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "code_blocks.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(blocks, f, ensure_ascii=False)
        vals["artifact.code_blocks"] = p
    return vals


def _rank(chain: Dict[str, Result], root: str, metrics: List[str]):
    key = [0 if chain[root].status == "error" else 1]
    for name in metrics:
        v = -1.0
        for r in chain.values():
            if name in r.metrics:
                v = float(r.metrics[name])
                break
        key.append(v)
    return tuple(key)


def evaluate_prompt(path: str, manifests: List[Manifest], config: dict) -> dict:
    """Run the applicable evaluators on one prompt. config: workroot, no_llm, artifacts {kind: file}.
    Returns {prompt, results {name: Result}, runs {root: [{name: Result}, ...]}, order [names]}."""
    prompt = read_prompt(path)
    workroot = config.get("workroot") or "work"
    no_llm = bool(config.get("no_llm"))
    artifacts = config.get("artifacts") or {}
    by_name = {m.name: m for m in manifests}
    results: Dict[str, Result] = {}
    runs: Dict[str, List[Dict[str, Result]]] = {}
    base_cfg = {"no_llm": no_llm, "run": 1, "runs": 1}

    if CLASSIFY in by_name:
        r = run_one(by_name[CLASSIFY], prompt, {}, workroot, base_cfg)
        results[CLASSIFY] = r
        for k, v in r.outputs.items():
            if k.startswith("prompt."):
                prompt[k[len("prompt."):]] = v
    kinds = list(prompt.get("kinds") or [])
    for kind in artifacts:  # a supplied artifact is evaluated as its kind whatever classify said
        if kind not in kinds:
            kinds.append(kind)
    prompt["kinds"] = kinds
    if (prompt.get("stage") or not kinds) and not artifacts:
        return {"prompt": prompt, "results": results, "runs": runs, "order": list(results)}

    values = dict(_user_inputs(artifacts, workroot, prompt["name"]))
    selected = [m for m in select(manifests, kinds, no_llm) if m.name != CLASSIFY]
    planned = order(selected)
    sel_names = {m.name for m in planned}
    done = set()
    for m in planned:
        if m.name in done:
            continue
        n = m.resolved_repeat()
        if n <= 1:
            res = run_one(m, prompt, values, workroot, base_cfg)
            results[m.name] = res
            values.update(res.outputs)
            done.add(m.name)
            continue
        members = [x for x in planned if x.name == m.name or x.name in set(downstream(selected, m.name)) & sel_names]
        attempts = []
        for k in range(1, n + 1):
            vals_k = dict(values)
            chain: Dict[str, Result] = {}
            for x in members:
                res = run_one(x, prompt, vals_k, workroot, {"no_llm": no_llm, "run": k, "runs": n}, run_tag=f"run{k}")
                chain[x.name] = res
                vals_k.update(res.outputs)
            attempts.append((chain, vals_k))
        best_chain, best_vals = max(attempts, key=lambda a: _rank(a[0], m.name, m.select_best_by))
        runs[m.name] = [a[0] for a in attempts]
        results.update(best_chain)
        values.update({k: v for k, v in best_vals.items() if k not in values})
        done.update(x.name for x in members)
    return {"prompt": prompt, "results": results, "runs": runs, "order": [m.name for m in planned]}
