"""Compare the linguist-prompts harness scripts with lpeval on the same artifacts (no model needed).

usage: python tools/parity_check.py --old-scripts PATH/linguist-prompts/scripts --iso rus \
           [--lemmatizer FILE ...] [--ontology FILE ...] [--prompts-repo PATH/linguist-prompts]

For each lemmatizer: harness eval_prompt.run_quality(text, iso) vs lpeval lemma-accuracy (`lpeval run --no-llm`).
For each ontology:   harness eval_compare.compare_ontology vs lpeval ontology-compare.
Environment (LP_UD_GOLD, LINGUA_RULES, LP_ONTO_REFS) is shared by both. Exit 1 on any difference.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def lpeval_report(kind, path, iso, prompts_repo):
    d = tempfile.mkdtemp(prefix="parity_")
    prompt = os.path.join(d, "prompt.md")
    with open(prompt, "w", encoding="utf-8") as f:
        f.write(f"Parity check prompt. ISO 639-3: {iso}\n")
    env = dict(os.environ, PYTHONPATH=os.path.join(HERE, "lib") + os.pathsep + HERE)
    if prompts_repo:
        env["LP_PROMPTS_REPO"] = prompts_repo
    js = os.path.join(d, "r.json")
    subprocess.run([sys.executable, "-m", "lpeval", "run", "--no-llm", "--artifact", f"{kind}={path}",
                    "--out", os.path.join(d, "r.md"), "--json", js, "--workdir", os.path.join(d, "w"), prompt],
                   cwd=HERE, env=env, capture_output=True, text=True)
    return json.load(open(js, encoding="utf-8"))["reports"][0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--old-scripts", required=True)
    ap.add_argument("--iso", required=True)
    ap.add_argument("--lemmatizer", nargs="*", default=[])
    ap.add_argument("--ontology", nargs="*", default=[])
    ap.add_argument("--prompts-repo", default="")
    a = ap.parse_args()
    sys.path.insert(0, os.path.abspath(a.old_scripts))
    import eval_compare  # noqa: E402  (the harness modules)
    import eval_prompt  # noqa: E402
    diffs = 0
    for path in a.lemmatizer:
        old = eval_prompt.run_quality(open(path, encoding="utf-8", errors="replace").read(), a.iso)
        old.pop("unilemma", None)
        new = dict(lpeval_report("lemmatizer", path, a.iso, a.prompts_repo).get("quality") or {})
        new.pop("unilemma", None)
        same = old == new
        diffs += not same
        print(f"{'SAME' if same else 'DIFF'} lemmatizer {os.path.basename(path)}: "
              f"old {old.get('accuracy')} new {new.get('accuracy')}")
        if not same:
            for k in sorted(set(old) | set(new)):
                if old.get(k) != new.get(k):
                    print(f"    {k}: old={old.get(k)!r} new={new.get(k)!r}")
    for path in a.ontology:
        old = eval_compare.compare_ontology(open(path, encoding="utf-8", errors="replace").read(), a.iso,
                                            a.prompts_repo or os.path.dirname(os.path.abspath(a.old_scripts)))
        old.setdefault("kind", "ontology")
        new = lpeval_report("ontology", path, a.iso, a.prompts_repo or os.path.dirname(os.path.abspath(a.old_scripts))).get("compare")
        same = old == new
        diffs += not same
        print(f"{'SAME' if same else 'DIFF'} ontology {os.path.basename(path)}: old ok={old.get('ok')} new ok={(new or {}).get('ok')}")
        if not same:
            print(f"    old={json.dumps(old, ensure_ascii=False)[:400]}\n    new={json.dumps(new, ensure_ascii=False)[:400]}")
    print(f"{diffs} difference(s)")
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
