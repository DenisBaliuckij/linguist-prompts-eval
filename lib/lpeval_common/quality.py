"""Lemmatization-QUALITY test for the prompt-eval pipeline.

Instead of only checking that a produced lemmatizer parses as Clingo, this EXECUTES
the lemmatizer a prompt produces and measures how often it returns the correct lemma.

Input lemmatizer: a Python ```python block (or a .py file) that exposes a lemmatize
callable -- a class `Lemmatizer`/`*Lemmatizer` with `.lemmatize(form, upos, features)`,
or a top-level `lemmatize(form, upos=..., features=...)`.

Gold `form -> lemma` cases: either a JSON list (each {form, lemma, upos, features}),
or built by INVERTING the lingua-rules golden paradigm tests
(tests/<iso>/*.paradigm.yaml : lemma + features -> expected form) into
(form, upos, features) -> lemma. That reuses the rules project's own reviewed gold.

Usage:
  python eval_quality.py --code lemmatizer.py --gold holdout.json
  python eval_quality.py --code model_output.md --lingua-rules /path --iso hye
Reports exact-match accuracy overall and per UPOS. Pipeline hook: score_quality().
"""
from __future__ import annotations
import argparse, glob, importlib.util, json, os, re, sys, tempfile, unicodedata, collections

CODE_BLOCK = re.compile(r"```[A-Za-z0-9_+.-]*[ \t]*\n(.*?)```", re.DOTALL)
CAT2UPOS = {"nouns": "NOUN", "verbs": "VERB", "adjectives": "ADJ", "pronouns": "PRON",
            "adverbs": "ADV", "determiners": "DET", "numerals": "NUM"}


def nfc(s): return unicodedata.normalize("NFC", s) if isinstance(s, str) else s


# ---- extract a Python lemmatizer from model output or a .py file ----------------
def extract_python(text: str) -> str | None:
    """Return the most lemmatizer-like python code block, or the whole text if it is code."""
    blocks = [b.strip() for b in CODE_BLOCK.findall(text) if b.strip()]
    cands = [b for b in blocks if re.search(r"\bdef\s+lemmatize\b|class\s+\w*[Ll]emmatizer", b)]
    if cands:
        return max(cands, key=len)
    if blocks:  # any python-looking block
        py = [b for b in blocks if re.search(r"\b(def|class|import|return)\b", b)]
        if py:
            return max(py, key=len)
    if re.search(r"\bdef\s+lemmatize\b|class\s+\w*[Ll]emmatizer", text):  # bare code, no fences
        return text
    return None


def load_callable(code: str):
    """exec code in an isolated module; return a function form->lemma."""
    d = tempfile.mkdtemp(prefix="lemq_")
    path = os.path.join(d, "gen_lemmatizer.py")
    open(path, "w", encoding="utf-8").write(code)
    spec = importlib.util.spec_from_file_location("gen_lemmatizer", path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, d)
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(d)
    # a class with a lemmatize method?
    classes = [getattr(mod, n) for n in dir(mod)
               if isinstance(getattr(mod, n), type) and hasattr(getattr(mod, n), "lemmatize")]
    classes.sort(key=lambda c: (0 if c.__name__.lower().endswith("lemmatizer") else 1, len(c.__name__)))
    if classes:
        Cls = classes[0]
        inst = None
        for kw in ({"dev_path": os.path.join(os.getcwd(), "development.tsv")}, {}):
            try:
                inst = Cls(**kw); break
            except Exception:
                continue
        if inst is None:
            inst = Cls.__new__(Cls)
        return lambda f, u, ft: inst.lemmatize(f, u, ft)
    if hasattr(mod, "lemmatize"):  # top-level function
        return lambda f, u, ft: mod.lemmatize(f, u, ft)
    raise RuntimeError("no lemmatize callable found")


def get_lemma(res):
    if isinstance(res, dict):
        for k in ("lemma", "Lemma", "result"):
            if k in res:
                return res[k]
        return None
    return res


# ---- build gold form->lemma from lingua-rules paradigm yamls --------------------
def _parse_paradigm_yaml(text: str):
    """Minimal parser for lingua-rules *.paradigm.yaml (one or more --- docs)."""
    out = []
    for doc in re.split(r"(?m)^---\s*$", text):
        if not doc.strip():
            continue
        lemma = None; category = None; cases = []
        mlemma = re.search(r"(?m)^lemma:\s*(.+?)\s*$", doc)
        mcat = re.search(r"(?m)^category:\s*(.+?)\s*$", doc)
        if mlemma:
            lemma = mlemma.group(1).strip().strip('"\'')
        if mcat:
            category = mcat.group(1).strip()
        # each case: a block with features (key: val lines) then expected:
        for cm in re.finditer(r"(?ms)^- features:\s*\n(.*?)^\s*expected:\s*(.+?)\s*$", doc):
            feats_block, expected = cm.group(1), cm.group(2).strip().strip('"\'')
            feats = {}
            for fm in re.finditer(r"(?m)^\s+([A-Za-z_]+):\s*(.+?)\s*$", feats_block):
                feats[fm.group(1)] = fm.group(2).strip()
            cases.append((feats, expected))
        if lemma and cases:
            out.append((lemma, category, cases))
    return out


# lingua-rules paradigm "forms" are, for some languages, a romanized and/or
# morpheme-SEGMENTED teaching representation (e.g. Armenian `ankyun-ner-ic`, Tajik
# `bas-ad`, `bas!`), NOT a natural surface form. A real lemmatizer outputs real
# orthography, so it can never match those -> ~0% accuracy that means nothing. Treat a
# form as a usable surface token only if it has no whitespace, segmentation hyphen,
# `!`/`?`, or digit. If most of a language's gold is non-surface, it is unusable as a
# lemmatizer oracle and we say so instead of reporting a misleading 0%.
_NONSURFACE = re.compile(r"[\s!?0-9]|-")


def _surface_like(s: str) -> bool:
    return bool(s) and not _NONSURFACE.search(s)


def _raw_lingua_rules_cases(root: str, iso: str):
    tdir = os.path.join(root, "tests", iso)
    cases = []
    for f in sorted(glob.glob(os.path.join(tdir, "*.paradigm.yaml"))):
        for lemma, category, cs in _parse_paradigm_yaml(open(f, encoding="utf-8").read()):
            upos = CAT2UPOS.get(category, (category or "X").upper())
            for feats, form in cs:
                if not form or not lemma:
                    continue
                featstr = "|".join(f"{k}={v}" for k, v in feats.items()) or "_"
                cases.append({"form": form, "lemma": lemma, "upos": upos, "features": featstr})
    return cases


def lingua_rules_gold_quality(root: str, iso: str) -> dict:
    """Is this language's lingua-rules gold usable as a lemmatizer oracle?"""
    raw = _raw_lingua_rules_cases(root, iso)
    surf = [c for c in raw if _surface_like(c["form"]) and _surface_like(c["lemma"])]
    return {"total": len(raw), "surface_like": len(surf),
            "fraction": round(len(surf) / len(raw), 3) if raw else 0.0}


def build_gold_from_lingua_rules(root: str, iso: str, cap: int = 400, strict: bool = True):
    """Gold form->lemma cases from lingua-rules. strict=True keeps only natural surface
    forms (drops romanized/segmented teaching forms), so accuracy reflects real quality."""
    cases = _raw_lingua_rules_cases(root, iso)
    if strict:
        cases = [c for c in cases if _surface_like(c["form"]) and _surface_like(c["lemma"])]
    seen = set(); uniq = []
    for c in cases:
        k = (c["form"], c["upos"], c["lemma"])
        if k in seen:
            continue
        seen.add(k); uniq.append(c)
    return uniq[:cap]


def build_gold_from_ud(conllu_path: str, cap: int = 1500,
                       keep_identity: bool = True, dedup: bool = False):
    """Real surface form->lemma pairs from a UD .conllu file (integer-id syntactic words,
    skip PUNCT/SYM/NUM/X).

    Defaults build a STANDARD token-level lemmatization gold, matching how UD lemma
    accuracy is normally reported:
      * keep_identity=True  -- keep tokens where form==lemma (uninflected words). These
        are a large, legitimate part of lemmatization (a lemmatizer must return them
        unchanged); dropping them turns the metric into "accuracy on inflected forms
        only", which understates real accuracy ~3x.
      * dedup=False         -- keep every token occurrence, so frequent words carry their
        natural weight (token accuracy, not deduplicated type accuracy).
    For a LEXICON (training resource) pass dedup=True and a large cap: there the goal is
    coverage of distinct forms, not a frequency-weighted sample.
    """
    skip = {"PUNCT", "SYM", "NUM", "X"}
    cases, seen = [], set()
    for line in open(conllu_path, encoding="utf-8", errors="replace"):
        line = line.rstrip("\n")
        if not line or line.startswith("#"):
            continue
        cols = line.split("\t")
        if len(cols) != 10 or "-" in cols[0] or "." in cols[0]:
            continue
        form, lemma, upos, feats = cols[1], cols[2], cols[3], cols[5]
        if upos in skip or not form or not lemma or lemma == "_":
            continue
        if not keep_identity and form.lower() == lemma.lower():
            continue
        if dedup:
            k = (form, upos, lemma)
            if k in seen:
                continue
            seen.add(k)
        cases.append({"form": form, "lemma": lemma, "upos": upos, "features": feats or "_"})
    return cases[:cap]


# ---- score ----------------------------------------------------------------------
def score_quality(lemmatizer_code: str, gold: list, cwd: str | None = None) -> dict:
    """Run the lemmatizer over gold cases; return accuracy + per-UPOS. Never raises."""
    rep = {"ran": False, "n": 0, "exact": 0, "accuracy": None, "by_upos": {}, "error": None}
    old = os.getcwd()
    if cwd:
        os.chdir(cwd)
    try:
        fn = load_callable(lemmatizer_code)
    except Exception as e:
        rep["error"] = f"load: {type(e).__name__}: {e}"
        if cwd:
            os.chdir(old)
        return rep
    by = collections.defaultdict(lambda: [0, 0]); n = exact = exc = 0
    # Secondary signals: accuracy on INFLECTED forms only (form != lemma, the hard cases
    # that need real morphology) and the IDENTITY baseline (score of a trivial
    # `return form`), so "token accuracy" can be read as lift over trivial, not in a vacuum.
    n_infl = exact_infl = ident_correct = 0
    for c in gold:
        n += 1; u = c["upos"]
        is_infl = nfc(c["form"].lower()) != nfc(c["lemma"].lower())
        if is_infl:
            n_infl += 1
        if nfc(c["form"]) == nfc(c["lemma"]):
            ident_correct += 1
        try:
            try:
                res = fn(c["form"], u, c.get("features", "_"))
            except TypeError:
                res = fn(c["form"], u, "_")
            pred = get_lemma(res)
        except Exception:
            exc += 1; by[u][1] += 1; continue
        by[u][1] += 1
        if pred is not None and nfc(str(pred)) == nfc(c["lemma"]):
            exact += 1; by[u][0] += 1
            if is_infl:
                exact_infl += 1
    if cwd:
        os.chdir(old)
    rep.update(ran=True, n=n, exact=exact, exceptions=exc,
               n_inflected=n_infl, exact_inflected=exact_infl,
               inflected_accuracy=round(exact_infl / n_infl, 4) if n_infl else None,
               identity_baseline=round(ident_correct / n, 4) if n else None,
               accuracy=round(exact / n, 4) if n else None,
               by_upos={u: {"correct": v[0], "total": v[1],
                            "acc": round(v[0] / v[1], 3) if v[1] else None} for u, v in sorted(by.items())})
    return rep


def lexicon_floor(gold: list, dev_dir: str | None) -> float | None:
    """Accuracy of a do-NOTHING lemmatizer that only looks the form up in the supplied
    dev lexicon (development.tsv) and returns the form unchanged on a miss. This is what
    ANY runnable class scores for free, because the grader's skeleton __init__ loads that
    lexicon. A generated lemmatizer only demonstrates real morphology if it clears this
    line; a score BELOW it means the generated rules destroyed correct lexicon hits.
    Returns None when no dev lexicon is available."""
    if not dev_dir:
        return None
    tsv = os.path.join(dev_dir, "development.tsv")
    if not os.path.exists(tsv):
        return None
    lex, anyf = {}, {}
    try:
        with open(tsv, encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\n").split("\t")
                if len(p) >= 2:
                    lex[(p[0].lower(), p[2] if len(p) > 2 else "_")] = p[1]
                    anyf.setdefault(p[0].lower(), p[1])
    except Exception:  # noqa: BLE001
        return None
    if not gold:
        return None
    hit = 0
    for c in gold:
        v = lex.get((c["form"].lower(), c["upos"]))
        if v is None:
            v = anyf.get(c["form"].lower())
        pred = v if v is not None else c["form"]
        if nfc(pred) == nfc(c["lemma"]):
            hit += 1
    return round(hit / len(gold), 4)


def rules_only_accuracy(code: str, gold: list) -> float | None:
    """Re-score the generated lemmatizer with the dev lexicon WITHHELD (run in an empty
    dir so development.tsv is not found), so only the model's OWN inlined rules/data
    count. The cleanest measure of what the prompt + model actually contribute."""
    try:
        empty = tempfile.mkdtemp(prefix="nolex_")
        q = score_quality(code, gold, cwd=empty)
        return q.get("accuracy")
    except Exception:  # noqa: BLE001
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", required=True, help="model output (.md/.txt) or a .py lemmatizer")
    ap.add_argument("--gold", help="JSON list of {form,lemma,upos,features}")
    ap.add_argument("--lingua-rules", help="lingua-rules root (with tests/<iso>)")
    ap.add_argument("--iso")
    ap.add_argument("--cwd", help="working dir for the lemmatizer (where development.tsv lives)")
    args = ap.parse_args()
    text = open(args.code, encoding="utf-8", errors="replace").read()
    code = extract_python(text) if not args.code.endswith(".py") else text
    if not code:
        print(json.dumps({"error": "no python lemmatizer found in input"})); sys.exit(2)
    if args.gold:
        gold = json.load(open(args.gold, encoding="utf-8"))
    elif args.lingua_rules and args.iso:
        gold = build_gold_from_lingua_rules(args.lingua_rules, args.iso)
    else:
        print(json.dumps({"error": "need --gold or (--lingua-rules and --iso)"})); sys.exit(2)
    rep = score_quality(code, gold, cwd=args.cwd or os.path.dirname(os.path.abspath(args.code)))
    rep["gold_cases"] = len(gold)
    print(json.dumps(rep, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
