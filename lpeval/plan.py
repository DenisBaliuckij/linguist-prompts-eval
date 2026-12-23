"""Which evaluators apply to a prompt, and in what order they run."""
from __future__ import annotations

from typing import Iterable, List

from .manifest import Manifest


def select(manifests: List[Manifest], kinds: Iterable[str], no_llm: bool) -> List[Manifest]:
    """Evaluators whose applies_to meets the prompt's kinds (or is "*"); without the LLM ones when no_llm."""
    kinds = set(kinds)
    return [m for m in manifests
            if ("*" in m.applies_to or kinds & set(m.applies_to)) and not (no_llm and m.needs_llm)]


def order(selected: List[Manifest]) -> List[Manifest]:
    """Level-by-level topological order: an evaluator runs after every selected evaluator that produces
    a key it consumes; within a level by name. Keys no selected evaluator produces (user artifacts,
    or inputs that will be missing) impose no order. Assumes no cycle (lpeval check reports cycles)."""
    producer = {k: m.name for m in selected for k in m.produces}
    deps = {m.name: {producer[k] for k in m.consumes if k in producer and producer[k] != m.name}
            for m in selected}
    by_name = {m.name: m for m in selected}
    done, out = set(), []
    while len(done) < len(selected):
        level = sorted(n for n, d in deps.items() if n not in done and d <= done)
        if not level:  # a cycle slipped through: run the rest by name rather than hang
            level = sorted(n for n in deps if n not in done)
        out.extend(by_name[n] for n in level)
        done.update(level)
    return out


def downstream(manifests: List[Manifest], root: str) -> List[str]:
    """Names of the evaluators that transitively consume what `root` produces (sorted)."""
    by_name = {m.name: m for m in manifests}
    keys = set(by_name[root].produces) if root in by_name else set()
    found = set()
    changed = True
    while changed:
        changed = False
        for m in manifests:
            if m.name != root and m.name not in found and set(m.consumes) & keys:
                found.add(m.name)
                keys |= set(m.produces)
                changed = True
    return sorted(found)
