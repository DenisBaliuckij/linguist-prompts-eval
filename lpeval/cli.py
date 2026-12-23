"""lpeval run | list | check -- see README.md."""
from __future__ import annotations

import argparse
import json
import os
import sys

from .discover import check, discover
from .manifest import ManifestError
from .pipeline import evaluate_prompt
from .report import exit_code, render

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def default_roots():
    env = os.environ.get("LPEVAL_EVALUATORS", "")
    if env:
        return [d for d in env.split(os.pathsep) if d]
    return [os.path.join(REPO, "with-llm"), os.path.join(REPO, "without-llm")]


def _artifact(s: str):
    if "=" not in s:
        raise argparse.ArgumentTypeError("expected KIND=FILE, e.g. lemmatizer=my_lemmatizer.py")
    kind, path = s.split("=", 1)
    if kind not in ("lemmatizer", "ontology", "rules", "usecases"):
        raise argparse.ArgumentTypeError(f"unknown artifact kind '{kind}' (lemmatizer, ontology, rules, usecases)")
    if not os.path.isfile(path):
        raise argparse.ArgumentTypeError(f"no such file: {path}")
    return kind, path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="lpeval", description="Evaluate linguist-prompts prompts with evaluator scripts.")
    ap.add_argument("--evaluators", nargs="+", metavar="DIR", help="evaluator folders (default: with-llm/ and without-llm/)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="evaluate prompt files")
    r.add_argument("prompts", nargs="+")
    r.add_argument("--no-llm", action="store_true", help="only without-llm/ evaluators (supply artifacts with --artifact)")
    r.add_argument("--artifact", action="append", type=_artifact, default=[], metavar="KIND=FILE",
                   help="a ready-made lemmatizer / ontology / rules / usecases file to score")
    r.add_argument("--out", default="prompt_eval.md", help="Markdown report (default prompt_eval.md)")
    r.add_argument("--json", help="also write the full results as JSON")
    r.add_argument("--workdir", default="work", help="per-evaluator working directories (default ./work)")
    sub.add_parser("list", help="show the evaluators")
    sub.add_parser("check", help="validate the evaluator manifests")
    a = ap.parse_args(argv)
    roots = a.evaluators or default_roots()
    try:
        manifests = discover(roots)
    except ManifestError as e:
        print(f"lpeval: {e}", file=sys.stderr)
        return 2
    if a.cmd == "check":
        problems = check(manifests)
        for p in problems:
            print("problem:", p)
        print(f"{len(manifests)} evaluators, {len(problems)} problem(s)")
        return 1 if problems else 0
    if a.cmd == "list":
        for m in manifests:
            kinds = ",".join(m.applies_to)
            print(f"{m.name:22} {m.folder:12} {kinds:28} {m.description}")
        return 0
    problems = check(manifests)
    if problems:
        print("lpeval: fix the evaluator manifests first:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 2
    cfg = {"workroot": a.workdir, "no_llm": a.no_llm, "artifacts": dict(a.artifact)}
    evals = []
    for p in a.prompts:
        print(f"[lpeval] {p}", file=sys.stderr, flush=True)
        evals.append(evaluate_prompt(p, manifests, cfg))
    md, js, reports = render(evals)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(md)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(js, f, ensure_ascii=False, indent=1, default=str)
    print(md)
    return exit_code(reports)


if __name__ == "__main__":
    sys.exit(main())
