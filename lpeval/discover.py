"""Find evaluator directories (each holding an evaluator.yaml) and check them as a set."""
from __future__ import annotations

import os
from typing import Dict, List

from .manifest import Manifest, load_manifest


def discover(roots: List[str]) -> List[Manifest]:
    """Load every <root>/<evaluator>/evaluator.yaml; sorted by name. Raises ManifestError on a bad one."""
    out = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        for entry in sorted(os.listdir(root)):
            d = os.path.join(root, entry)
            if os.path.isfile(os.path.join(d, "evaluator.yaml")):
                out.append(load_manifest(d))
    return sorted(out, key=lambda m: m.name)


def check(manifests: List[Manifest]) -> List[str]:
    """Problems of the set: duplicate names, a key produced by two evaluators, a consume/produce cycle."""
    problems = []
    seen: Dict[str, str] = {}
    for m in manifests:
        if m.name in seen:
            problems.append(f"duplicate evaluator name '{m.name}' ({seen[m.name]} and {m.path})")
        seen.setdefault(m.name, m.path)
    producers: Dict[str, List[str]] = {}
    for m in manifests:
        for k in m.produces:
            producers.setdefault(k, []).append(m.name)
    for k, names in sorted(producers.items()):
        if len(names) > 1:
            problems.append(f"key '{k}' is produced by more than one evaluator: {', '.join(names)}")
    # cycle: edge a -> b when b consumes something a produces
    edges = {m.name: sorted({c.name for c in manifests if set(c.consumes) & set(m.produces) and c.name != m.name})
             for m in manifests}
    state: Dict[str, int] = {}

    def visit(n, path):
        state[n] = 1
        for nxt in edges.get(n, []):
            if state.get(nxt) == 1:
                problems.append("dependency cycle: " + " -> ".join(path + [n, nxt]))
                return True
            if state.get(nxt) is None and visit(nxt, path + [n]):
                return True
        state[n] = 2
        return False
    for n in sorted(edges):
        if state.get(n) is None and visit(n, []):
            break
    return problems
