"""Lemmatizer scoring steps (moved from linguist-prompts scripts/eval_prompt.py).

run_quality      execute a produced Python lemmatizer on gold (UD test split, else lingua-rules paradigms)
lingua_rules_tests   lingua-rules golden paradigm tests for the language
clingo_check / run_clingo_lemma / test_lemmatizer   Clingo validation and the LLM-written driver test
unilemma_baseline    the lab's universal lemmatizer on the same gold (optional, UNILEMMA_URL)

Environment (read at call time): LINGUA_RULES (default /lingua-rules), LP_UD_GOLD, LP_AUTO, UNILEMMA_URL.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request

from . import quality as eval_quality
from . import ud
from .legacy import attach_note, needs_attachments, norm


def lingua_rules_root() -> str:
    return os.environ.get("LINGUA_RULES", "/lingua-rules")


def unilemma_baseline(iso, gold):
    url = os.environ.get("UNILEMMA_URL", "")
    if not (url and gold):
        return None
    forms = [g["form"] for g in gold]
    try:
        body = json.dumps({"text": " ".join(forms), "lid": "interpretable",
                           "generate": "template", "hint": iso or ""}).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as r:
            d = json.load(r)
    except Exception:  # noqa: BLE001
        return None
    pm = {}
    for seg in d.get("segments", []):
        for t in seg.get("tokens", []):
            pm.setdefault(t.get("form"), t.get("lemma"))
    hit = sum(1 for g in gold if norm(pm.get(g["form"], "")) == norm(g["lemma"]))
    return {"acc": hit / len(gold), "n": len(gold)}


def clingo_check(lp: str):
    """Return (ok, detail). ok=True if the block parses + grounds under Clingo; None if clingo is absent."""
    try:
        import clingo
    except Exception as e:  # noqa: BLE001
        return None, f"clingo-unavailable:{e}"
    try:
        ctl = clingo.Control(["--warn=none"])
        ctl.add("base", [], lp)
        ctl.ground([("base", [])])
        return True, "parsed+grounded"
    except Exception as e:  # noqa: BLE001
        return False, str(e).splitlines()[0][:160]


def run_clingo_lemma(program: str, timeout: int = 20):
    """Solve `program`, return the set of lemma/1 string args (the shown result), or None on error."""
    try:
        import clingo
    except Exception:  # noqa: BLE001
        return None
    found = set()
    try:
        ctl = clingo.Control(["--warn=none", "-n", "0"])
        ctl.add("base", [], program)
        ctl.ground([("base", [])])

        def on_model(m):  # collect shown lemma/1 atoms
            for sym in m.symbols(shown=True):
                if sym.name == "lemma" and len(sym.arguments) == 1:
                    a = sym.arguments[0]
                    found.add(a.string if a.type == clingo.SymbolType.String else str(a))
        ctl.solve(on_model=on_model)
    except Exception:  # noqa: BLE001
        return None
    return found


def test_lemmatizer(blocks, iso, llm_json, timeout: int = 600) -> dict:
    """LLM-assisted testing: the LLM writes form->lemma cases + a runnable Clingo driver per case;
    we execute each driver and score exact/normalized accuracy. `llm_json(system, user, timeout)`
    is injected (lpeval_common.llm.llm_json) so this module needs no model by itself."""
    from .llm import TEST_SYS
    res = {"ran": False, "total": 0, "passed": 0, "accuracy": None, "detail": ""}
    if not blocks:
        res["detail"] = "no lemmatizer to test"; return res
    lemmatizer = "\n\n".join(blocks)
    user = (f"Target language ISO 639-3: {iso or 'unknown'}.\n\nLemmatizer (Clingo):\n```\n{lemmatizer}\n```")
    try:
        data = llm_json(TEST_SYS, user, timeout=timeout)
    except Exception as e:  # noqa: BLE001
        res["detail"] = f"llm_test_error:{str(e)[:120]}"; return res
    cases = [c for c in (data.get("cases") or []) if isinstance(c, dict) and c.get("form") and c.get("lemma")]
    if not cases:
        res["detail"] = "no test cases returned"; return res
    passed, total, misses = 0, 0, []
    for c in cases[:10]:
        prog = c.get("program") or (lemmatizer + f'\nform("{c["form"]}").\n#show lemma/1.')
        out = run_clingo_lemma(prog)
        if out is None:
            continue  # clingo unavailable or program error -> skip (not counted)
        total += 1
        exp = norm(c["lemma"])
        if any(norm(x) == exp for x in out):
            passed += 1
        else:
            misses.append({"form": c["form"], "expected": c["lemma"], "got": sorted(out)[:3]})
    res["total"], res["passed"] = total, passed
    if total:
        res["ran"] = True
        res["accuracy"] = round(passed / total, 2)
        res["detail"] = "" if not misses else f"{len(misses)} miss(es); e.g. " + \
            ", ".join(f"{m['form']}->{m['got'] or '∅'} (want {m['expected']})" for m in misses[:3])
    else:
        res["detail"] = "clingo could not run the drivers"
    return res


def lingua_rules_tests(iso, timeout: int = 300) -> dict:
    """If lingua-rules already has this language, run its golden-file paradigm tests
    (`lingua-rules test <iso>`) as a grounding step. Reports pass/fail; does not gate."""
    res = {"available": False, "ran": False, "passed": None, "summary": "", "detail": ""}
    if not iso:
        res["detail"] = "no ISO code in prompt"; return res
    root = lingua_rules_root()
    has_tests = os.path.isdir(os.path.join(root, "tests", iso))
    has_rules = os.path.isdir(os.path.join(root, "rules", iso))
    if not (has_tests or has_rules):
        res["detail"] = "lingua-rules has no rules/tests for this language"; return res
    res["available"] = True
    if not has_tests:
        res["detail"] = "rules present but no golden tests in lingua-rules"; return res
    env = {**os.environ, "PYTHONPATH": os.path.join(root, "src") + os.pathsep + os.environ.get("PYTHONPATH", "")}
    for cmd in (["lingua-rules", "test", iso], [sys.executable, "-m", "lingua_rules.cli.main", "test", iso]):
        try:
            p = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=timeout, env=env)
        except FileNotFoundError:
            continue
        except subprocess.TimeoutExpired:
            res["detail"] = "lingua-rules tests timed out"; return res
        out = (p.stdout + ("\n" + p.stderr if p.stderr else "")).strip()
        res["ran"] = True
        res["passed"] = (p.returncode == 0)
        tail = [ln for ln in out.splitlines() if ln.strip()][-4:]
        res["summary"] = " / ".join(tail)[:300]
        res["detail"] = "" if res["passed"] else "lingua-rules golden tests failed"
        return res
    res["detail"] = "lingua-rules CLI not runnable (install the lingua-rules checkout)"
    return res


def run_quality(model_output: str, iso, with_unilemma: bool = False) -> dict:
    """Execute the produced Python lemmatizer and measure lemmatization QUALITY on gold:
    a staged UD test split (LP_UD_GOLD/<iso>.conllu, with the train-split dev lexicon fed as
    development.tsv) or, failing that, inverted lingua-rules paradigms. The gold used is
    returned under "gold" (callers drop it before reporting). Returns {ran, accuracy, n, detail, ...}."""
    res = {"ran": False, "accuracy": None, "n": 0, "detail": ""}
    if not iso:
        res["detail"] = "no ISO in prompt"; return res
    code = eval_quality.extract_python(model_output)
    if not code:
        res["detail"] = "no Python lemmatizer produced"; return res
    needs = needs_attachments(code)
    gold_path, dev_dir = ud.ensure_ud(iso)
    if gold_path:
        try:
            gold = eval_quality.build_gold_from_ud(gold_path)
        except Exception:  # noqa: BLE001
            gold = []
        if gold:
            q = eval_quality.score_quality(code, gold, cwd=(dev_dir or None))
            lexnote = " (dev lexicon: UD train split)" if dev_dir else " (no dev lexicon; rules only)"
            infl = q.get("inflected_accuracy"); base = q.get("identity_baseline")
            floor = eval_quality.lexicon_floor(gold, dev_dir) if dev_dir else None
            rules_only = eval_quality.rules_only_accuracy(code, gold) if q.get("ran") else None
            acc = q.get("accuracy")
            extra = ""
            if infl is not None:
                extra += f"; inflected-only {int(100*infl)}% ({q.get('exact_inflected',0)}/{q.get('n_inflected',0)})"
            if base is not None:
                extra += f"; identity baseline {int(100*base)}%"
            if floor is not None:
                extra += f"; lexicon floor {int(100*floor)}%"
            if rules_only is not None:
                extra += f"; rules-only {int(100*rules_only)}%"
            if floor is not None and acc is not None:
                lift = acc - floor
                if lift < -0.005:
                    extra += (f" — ⚠ the generated rules are NET-NEGATIVE: {int(100*acc)}% is "
                              f"{int(100*abs(lift))}pts BELOW the {int(100*floor)}% lexicon floor "
                              "(the model's rules overrode correct lexicon hits)")
                elif lift < 0.01:
                    extra += (" — note: the generated rules add ~nothing over the lexicon floor "
                              "(the score is essentially free lexicon lookup)")
            res.update(ran=q.get("ran", False), accuracy=acc, n=q.get("n", 0),
                       inflected_accuracy=infl, identity_baseline=base,
                       lexicon_floor=floor, rules_only=rules_only,
                       detail=q.get("error") or f"{q.get('exact', 0)}/{q.get('n', 0)} exact (token-level lemma accuracy) on {len(gold)} UD gold cases{lexnote}{extra}")
            res["gold"] = gold
            if with_unilemma:
                res["unilemma"] = unilemma_baseline(iso, gold)
            attach_note(res, needs)
            return res
    root = lingua_rules_root()
    if not os.path.isdir(os.path.join(root, "tests", iso)):
        res["detail"] = f"no lingua-rules gold for {iso}"; return res
    try:
        gq = eval_quality.lingua_rules_gold_quality(root, iso)
        gold = eval_quality.build_gold_from_lingua_rules(root, iso, strict=True)
    except Exception as e:  # noqa: BLE001
        res["detail"] = f"gold build error: {str(e)[:80]}"; return res
    if gq.get("fraction", 0) < 0.4 or len(gold) < 20:
        res["detail"] = (f"lingua-rules gold for {iso} is not natural surface forms "
                         f"({gq.get('surface_like', 0)}/{gq.get('total', 0)} usable) "
                         f"— unreliable oracle; use a UD treebank")
        res["gold_unreliable"] = True
        return res
    q = eval_quality.score_quality(code, gold)
    res.update(ran=q.get("ran", False), accuracy=q.get("accuracy"), n=q.get("n", 0),
               detail=q.get("error") or f"{q.get('exact', 0)}/{q.get('n', 0)} exact on {len(gold)} surface gold cases")
    res["gold"] = gold
    if with_unilemma:
        res["unilemma"] = unilemma_baseline(iso, gold)
    attach_note(res, needs)
    return res
