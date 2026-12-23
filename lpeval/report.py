"""Turn evaluator results into the harness's per-prompt report dicts and render the Markdown report."""
from __future__ import annotations

import os
import statistics
from typing import Dict, List, Optional

from lpeval_common import legacy

from .execute import Result

COMPARE_KINDS = ("ontology", "rules", "usecases")
NO_TEST = {"ran": False, "accuracy": None, "detail": "skipped (no valid lemmatizer)"}


def _out(results: Dict[str, Result], name: str, key: str, default=None):
    r = results.get(name)
    return r.outputs.get(key, default) if r is not None else default


def _acc(chain: Dict[str, Result]) -> Optional[float]:
    q = _out(chain, "lemma-accuracy", "quality") or {}
    if q.get("accuracy") is not None:
        return q["accuracy"]
    return (_out(chain, "llm-tests", "test") or {}).get("accuracy")


def _all_errored(ev: dict, root: str) -> bool:
    chains = ev["runs"].get(root)
    if chains:
        return all(c[root].status == "error" for c in chains if root in c)
    r = ev["results"].get(root)
    return r is not None and r.status == "error"


def _runs_fields(ev: dict, root: str) -> dict:
    chains = ev["runs"].get(root) or ([ev["results"]] if root in ev["results"] else [])
    n = len(chains) or 1
    ok = [c for c in chains if root in c and c[root].status != "error"]
    f = {"runs": n, "runs_ok": len(ok)}
    accs = sorted(a for a in (_acc(c) for c in ok) if a is not None)
    if accs:
        f.update(acc_runs=accs, acc_best=accs[-1], acc_min=accs[0], acc_max=accs[-1],
                 acc_median=statistics.median(accs))
    return f


def _compare(results: Dict[str, Result], kind: str) -> Optional[dict]:
    return _out(results, f"{kind}-compare", f"compare_{kind}")


def to_legacy(ev: dict) -> dict:
    """Rebuild the linguist-prompts harness report dict for one prompt from its evaluator results."""
    p, results = ev["prompt"], ev["results"]
    kinds = p.get("kinds") or []
    rep = {"prompt": p["name"], "iso": p.get("iso"), "iso_src": p.get("iso_src", ""),
           "prompt_kind": p.get("prompt_kind") or ("lemmatizer" if "lemmatizer" in kinds else
                                                   next((k for k in kinds if k in COMPARE_KINDS), "other")),
           "detected_kind": p.get("detected_kind"), "detected_reason": p.get("reason")}
    if set(results) <= {"classify"}:
        rep.update(status="skipped", stage=p.get("stage") or "other", quality_acc=None, score=0, runs=0,
                   diagnosis=[], what_wrong="", what_change="")
        return rep
    compare_kind = next((k for k in kinds if k in COMPARE_KINDS), None)
    if "lemmatizer" in kinds:
        rep["prompt_kind"] = "lemmatizer"
        quality = _out(results, "lemma-accuracy", "quality") or {"ran": False, "accuracy": None, "n": 0,
                                                                  "detail": "no lemmatizer to score"}
        clingo = _out(results, "clingo-validate", "clingo") or {}
        test = _out(results, "llm-tests", "test") or dict(NO_TEST)
        blocks = clingo.get("lp_blocks", 0) or 0
        failed = clingo.get("clingo_failed", 0) or 0
        rep.update(quality=quality, lp_blocks=blocks, clingo_parsed=clingo.get("clingo_parsed", 0) or 0,
                   clingo_failed=failed, signals=_out(results, "rubric", "signals") or {},
                   lingua_rules=_out(results, "lingua-rules-tests", "lingua_rules") or {}, test=test)
        if _out(results, "unilemma-baseline", "unilemma") is not None:
            quality["unilemma"] = _out(results, "unilemma-baseline", "unilemma")
        rep.update(_runs_fields(ev, "generate-lemmatizer"))
        if _all_errored(ev, "generate-lemmatizer"):
            rep.update(status="llm_error", error=results["generate-lemmatizer"].summary, quality_acc=None, score=0)
        else:
            qacc = quality.get("accuracy")
            quality_acc = qacc if qacc is not None else test.get("accuracy")
            rep["quality_acc"] = quality_acc
            min_acc = float(os.environ.get("PROMPT_EVAL_MIN_ACCURACY", "0") or 0)
            ident = quality.get("identity_baseline")
            if quality_acc is not None:
                ok = quality_acc >= min_acc if min_acc > 0 else (
                    quality_acc >= ident + 0.05 if ident is not None else quality_acc > 0)
            else:
                ok = bool(blocks) and failed == 0
            rep["status"] = "ok" if ok else "needs_work"
            if compare_kind and _compare(results, compare_kind) is not None:
                rep["compare"] = _compare(results, compare_kind)
                rep["compare_kind"] = compare_kind
    else:
        kind = compare_kind or "other"
        rep["prompt_kind"] = kind
        rep["compare_kind"] = kind
        rep["quality_acc"] = None
        rep.update(_runs_fields(ev, "generate-artifact"))
        if _all_errored(ev, "generate-artifact"):
            rep.update(status="llm_error", error=results["generate-artifact"].summary, score=0)
        else:
            cmp = _compare(results, kind) or {"kind": kind, "target": "", "ok": False, "wrong": [],
                                              "missing": [f"no {kind} artifact to compare "
                                                          f"(run with the model, or pass --artifact {kind}=FILE)"]}
            rep["compare"] = cmp
            rep["status"] = "ok" if cmp.get("ok") else "needs_work"
            rep["score"] = 100 if cmp.get("ok") else 0
    rep["diagnosis"], rep["what_wrong"], rep["what_change"] = legacy.diagnose(rep)
    return rep


def render(evals: List[dict]):
    """(markdown, json_obj) for a list of evaluate_prompt results."""
    reports = [to_legacy(ev) for ev in evals]
    md = legacy.to_markdown(reports)
    js = {"reports": reports,
          "evaluators": {ev["prompt"]["name"]: {n: r.to_dict() for n, r in ev["results"].items()} for ev in evals},
          "runs": {ev["prompt"]["name"]: {root: [{n: r.to_dict() for n, r in c.items()} for c in chains]
                                          for root, chains in ev["runs"].items()} for ev in evals}}
    return md, js, reports


def exit_code(reports: List[dict]) -> int:
    return 1 if any(r.get("status") not in ("ok", "skipped") for r in reports) else 0
