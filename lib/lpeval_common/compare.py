"""Compare a prompt-produced ONTOLOGY (JSON) or RULE SET (.lp) to the reference that
already exists on host, and report ONLY what is wrong or missing.

Why this module: ontology / use-case / rules prompts are NOT lemmatizers, so the
lemmatization-accuracy metric does not apply to them. For these the useful signal is a
conformance diff against what the lab already has on host:

  * ONTOLOGY (building_ontology*, GOLD OntoLing style): compare to a reference ontology
    INSTANCE for the same language when one exists in the repo/on host
    (languages/<lang>/*.json with meta.iso_code), otherwise to the GOLD OntoLing
    structural contract (building_ontology.md: required top-level modules, meta fields,
    no GOLD_ node at top level, valid JSON, 2500-5000 lines). Report only the checklist
    items that FAIL and the reference modules/nodes that are MISSING.

  * RULES (lingua-rules .lp): compare to lingua-rules rules/<iso> on host. Report the
    reference rule files / predicate heads the produced rules do NOT cover.

Every function fails soft (never raises); a comparison returns a dict the report renders
as a short "missing / wrong" bullet list, nothing else.
"""
from __future__ import annotations
import glob
import json
import os
import re

# GOLD OntoLing structural contract (building_ontology.md STRUCTURAL/VALIDATION rules).
GOLD_TOP_MODULES = ["Core_Foundations", "Phonetics_and_Phonology", "Morphology",
                    "Syntax", "Semantics", "Interfaces_and_Integration",
                    "Relations_and_Properties"]
META_REQUIRED = ["title", "version", "description", "sources", "language_name",
                 "iso_code", "classification", "gold_base_uri"]
ONTO_MIN_LINES, ONTO_MAX_LINES = 2500, 5000

_JSON_BLOCK = re.compile(r"```(?:json)?[ \t]*\n(.*?)```", re.DOTALL)
_LP_BLOCK = re.compile(r"```(?:clingo|prolog|lp|asp|lparse)?[ \t]*\n(.*?)```", re.DOTALL)


# --- extraction ------------------------------------------------------------------
def extract_json(text: str):
    """Return (obj, raw_text) for the largest JSON object in the model output, or
    (None, '') if nothing parses. Tries fenced ```json blocks first, then the largest
    brace-balanced span."""
    cands = []
    for m in _JSON_BLOCK.findall(text or ""):
        cands.append(m.strip())
    # whole-text / brace span fallback
    t = text or ""
    start = t.find("{")
    if start >= 0:
        depth = 0
        for i in range(start, len(t)):
            if t[i] == "{":
                depth += 1
            elif t[i] == "}":
                depth -= 1
                if depth == 0:
                    cands.append(t[start:i + 1])
                    break
    best, best_raw = None, ""
    for c in sorted(cands, key=len, reverse=True):
        try:
            obj = json.loads(c)
            if isinstance(obj, dict):
                return obj, c
        except Exception:  # noqa: BLE001
            continue
    return best, best_raw


def extract_lp_blocks(text: str):
    return [b.strip() for b in _LP_BLOCK.findall(text or "") if b.strip()]


# --- reference lookup ------------------------------------------------------------
# The reference ontologies live in the linguist-prompts repo (languages/*/*.json) and in any
# extra directories named by LP_ONTO_REFS (os.pathsep-separated), e.g. the GOLD base
# OntoLing.json and per-language gold instances. All lookups fail soft when a dir is absent.
def _reference_dirs():
    dirs = [d.strip() for d in os.environ.get("LP_ONTO_REFS", "").split(os.pathsep) if d.strip()]
    return [p for p in (os.path.expanduser(d) for d in dirs) if os.path.isdir(p)]


def _iter_reference_jsons(repo_root: str):
    paths = list(glob.glob(os.path.join(repo_root, "languages", "*", "*.json")))
    for d in _reference_dirs():
        paths += glob.glob(os.path.join(d, "*.json"))
    seen, out = set(), []
    for p in paths:
        ap = os.path.abspath(p)
        if ap not in seen:
            seen.add(ap); out.append(p)
    return sorted(out)


def _load_json(path):
    try:
        obj = json.load(open(path, encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:  # noqa: BLE001
        return None


def find_reference_ontology(iso: str, repo_root: str, exclude: str = ""):
    """Find an existing ontology INSTANCE for `iso` (meta.iso_code == iso), in the repo or
    on host. Returns (path, obj) or (None, None)."""
    if not iso:
        return None, None
    for path in _iter_reference_jsons(repo_root):
        if exclude and os.path.abspath(path) == os.path.abspath(exclude):
            continue
        obj = _load_json(path)
        if obj and str(obj.get("meta", {}).get("iso_code", "")).lower() == iso.lower():
            return path, obj
    return None, None


def find_gold_template(repo_root: str):
    """Find the GOLD OntoLing TEMPLATE (the general ontology of human language, e.g.
    ontologies/files/OntoLing.json) — a reference ontology with GOLD modules but NO
    per-language iso_code. Returns (path, obj) or (None, None)."""
    for path in _iter_reference_jsons(repo_root):
        base = os.path.basename(path).lower()
        obj = _load_json(path)
        if not obj:
            continue
        is_template_name = "ontoling" in base or "gold" in base
        no_iso = not obj.get("meta", {}).get("iso_code")
        has_gold_modules = any(m in obj for m in GOLD_TOP_MODULES)
        if has_gold_modules and (is_template_name or no_iso):
            return path, obj
    return None, None


def _content_modules(obj: dict):
    return [k for k in obj.keys() if k != "meta" and not k.startswith("GOLD_")]


def _node_names(obj, depth=2):
    """Collect dict keys down to `depth` levels (the structural node names)."""
    names = set()
    def walk(o, d):
        if d < 0 or not isinstance(o, dict):
            return
        for k, v in o.items():
            names.add(k)
            if d > 0:
                walk(v, d - 1)
    walk(obj, depth)
    return names


# --- ontology comparison ---------------------------------------------------------
def compare_ontology(text: str, iso: str, repo_root: str, apply_gold_contract: bool = True):
    """Diff a produced ontology against the host reference / GOLD contract.
    Returns {kind, target, missing[], wrong[], ok}. apply_gold_contract=False (e.g. for a
    use-case deliverable) skips the GOLD-specific module/meta/length checks and compares
    only validity + structure against a reference instance when one exists."""
    res = {"kind": "ontology" if apply_gold_contract else "structured deliverable",
           "target": "", "missing": [], "wrong": [], "ok": False}
    obj, raw = extract_json(text)
    if obj is None:
        res["wrong"].append("output is not valid JSON (no parseable object found)")
        return res
    nlines = raw.count("\n") + 1
    if apply_gold_contract:
        # structural contract checks (building_ontology.md VALIDATION/ANTI-PATTERNS)
        gold_at_top = [k for k in obj.keys() if k.startswith("GOLD_")]
        if gold_at_top:
            res["wrong"].append(f"GOLD_ node(s) left at top level: {', '.join(gold_at_top[:6])}")
        if "meta" not in obj:
            res["missing"].append("meta block")
        else:
            miss_meta = [k for k in META_REQUIRED if k not in obj["meta"]]
            if miss_meta:
                res["missing"].append("meta fields: " + ", ".join(miss_meta))

    ref_path, ref = find_reference_ontology(iso, repo_root)
    if ref is not None:
        res["target"] = f"reference ontology {os.path.relpath(ref_path, repo_root)}"
        # modules the reference HAS (with data) but the produced ontology dropped
        ref_mods = set(_content_modules(ref))
        gen_mods = set(_content_modules(obj))
        miss_mods = sorted(ref_mods - gen_mods)
        if miss_mods:
            res["missing"].append("top-level modules: " + ", ".join(miss_mods))
        # node coverage at the top 2 levels (report count + a few examples, not a wall)
        ref_nodes = _node_names(ref, depth=2)
        gen_nodes = _node_names(obj, depth=2)
        miss_nodes = sorted(ref_nodes - gen_nodes)
        if miss_nodes:
            head = ", ".join(miss_nodes[:12])
            more = f" (+{len(miss_nodes) - 12} more)" if len(miss_nodes) > 12 else ""
            res["missing"].append(f"{len(miss_nodes)} reference nodes: {head}{more}")
        # gross size shortfall vs reference
        try:
            ref_lines = len(json.dumps(ref, ensure_ascii=False, indent=2).split("\n"))
            if ref_lines and nlines < 0.5 * ref_lines:
                res["wrong"].append(f"~{int(100*nlines/ref_lines)}% the size of the reference "
                                    f"({nlines} vs {ref_lines} lines) — likely dropped content")
        except Exception:  # noqa: BLE001
            pass
    elif apply_gold_contract:
        tmpl_path, tmpl = find_gold_template(repo_root)
        if tmpl is not None:
            # diff against the real GOLD OntoLing template on host
            res["target"] = f"GOLD OntoLing template {os.path.basename(tmpl_path)}"
            miss_mods = sorted(set(_content_modules(tmpl)) - set(_content_modules(obj)))
            if miss_mods:
                res["missing"].append("GOLD modules: " + ", ".join(miss_mods))
            miss_nodes = sorted(_node_names(tmpl, depth=1) - _node_names(obj, depth=1))
            if miss_nodes:
                head = ", ".join(miss_nodes[:12])
                more = f" (+{len(miss_nodes) - 12} more)" if len(miss_nodes) > 12 else ""
                res["missing"].append(f"{len(miss_nodes)} GOLD template node(s): {head}{more}")
        else:
            res["target"] = "GOLD OntoLing structural contract (no template/reference on host)"
            present_mods = [m for m in GOLD_TOP_MODULES if m in obj]
            if not present_mods:
                res["missing"].append("all GOLD content modules (none of "
                                      + "/".join(GOLD_TOP_MODULES[:4]) + "… present)")
        # absolute length contract only applies when there is no reference to size against
        if nlines < ONTO_MIN_LINES:
            res["wrong"].append(f"too short: {nlines} lines (< {ONTO_MIN_LINES} — likely lost information/truncated)")
        elif nlines > ONTO_MAX_LINES:
            res["wrong"].append(f"too long: {nlines} lines (> {ONTO_MAX_LINES})")
    else:
        res["target"] = "valid JSON only (no reference deliverable on host to diff against)"
    res["ok"] = not res["missing"] and not res["wrong"]
    return res


# --- rules comparison ------------------------------------------------------------
_PRED_HEAD = re.compile(r"(?m)^\s*([a-z][A-Za-z0-9_]*)\s*(?:\(|:-|\.)")


def _predicate_heads(lp_text: str):
    return set(_PRED_HEAD.findall(lp_text or ""))


def compare_rules(text: str, iso: str, lingua_root: str):
    """Diff produced Clingo rules against lingua-rules rules/<iso>.
    Returns {kind, target, missing[], wrong[], ok}."""
    res = {"kind": "rules", "target": "", "missing": [], "wrong": [], "note": "", "ok": False}
    blocks = extract_lp_blocks(text)
    if not blocks:
        res["wrong"].append("no Clingo/.lp rule block produced")
        return res
    gen_heads = set()
    for b in blocks:
        gen_heads |= _predicate_heads(b)
    rules_dir = os.path.join(lingua_root, "rules", iso or "")
    if not iso or not os.path.isdir(rules_dir):
        res["target"] = "lingua-rules"
        res["ok"] = True  # produced rules but nothing to diff against — report-only
        res["note"] = f"produced rules, but lingua-rules has no rules/{iso or '?'} on host to diff against"
        return res
    res["target"] = f"lingua-rules rules/{iso}"
    ref_heads, ref_files = set(), []
    for f in sorted(glob.glob(os.path.join(rules_dir, "*.lp"))):
        ref_files.append(os.path.basename(f))
        try:
            ref_heads |= _predicate_heads(open(f, encoding="utf-8").read())
        except Exception:  # noqa: BLE001
            continue
    miss = sorted(ref_heads - gen_heads)
    if miss:
        head = ", ".join(miss[:15])
        more = f" (+{len(miss) - 15} more)" if len(miss) > 15 else ""
        res["missing"].append(f"{len(miss)} reference predicate(s): {head}{more}")
    res["ok"] = not res["missing"] and not res["wrong"]
    return res


# ---------------------------------------------------------------------------------------
# Prompt-type detection by DELIVERABLE (what the prompt asks the model to produce), not by
# keyword mentions. Prompts routinely NAME other artifacts as inputs ("russian_lemmatizer.py
# (Read-only)", "Input C: GOLD OntoLing ontology") or as the downstream purpose ("use-cases
# to evaluate a lemmatizer", "для разработки лемматизатора"); those mentions must not decide
# the type. Evidence is taken only from deliverable zones of each stage of the prompt:
#   * the stage title (markdown heading / first line), with purpose clauses cut off,
#   * Purpose/Назначение/Goal lines, Role/"You are"/"Your task" sentences and imperative
#     production lines (build/generate/write/... the OBJECT of the verb only),
#   * "Artifact A/B — ..." output declarations and a lemmatizer API to implement,
#   * the file name.
# Lines that declare INPUTS (read-only / inputs / attached / you have ...) are ignored.
# Stage prompts that EVALUATE an existing lemmatizer (Prompt 4) or REFINE it from an error
# report (Prompt 5) consume earlier artifacts and are reported as such, not scored.
# ---------------------------------------------------------------------------------------
_N_LEM = r"lemmatiz(?:er|ator)s?\b|лемматизатор\w*|_lemmatizer\.py\b|\bLemmatizer\b"
_N_ONTO = r"onth?olog\w*|онтолог\w*|ontoling|\bonto[\w{}]*\.json\b"
_N_UC = (r"use[- ]?cases?\b|юзкейс\w*|gold\b[^.;\n]{0,40}?\b(?:pairs|sets?|dataset)\b"
         r"|\bdevelopment\s*(?:\+|and|и)\s*holdout\b")
_N_RULES = r"lingua-?rules|lingrules|\.lp\b|\bclingo\b|\basp\s+rules|\b(?:inflection|grammar)\s+rules?\b"
_NOUNS = (("ontology", _N_ONTO), ("usecases", _N_UC), ("rules", _N_RULES))
_EVAL = r"\bevaluat\w*|\bassess\w*|\baudit\w*|\bQA\b|\bоценк\w*"
_REFINE = r"\brefine\w*|\brefinement\b|\biterat\w*|\bdiagnos\w*|\bдоработ\w*|\bисправ\w*|\bfix(?:es|ing)?\b"
_STAGE_CTX = r"lemmatiz|лемматиз|report|отч[её]т|error|ошиб|holdout|prompt\s*[34]|промпт\w*\s*[34]|metric|accuracy"
_VERB = (r"\b(?:build(?:ing)?|generat(?:e|es|ing)|writ(?:e|es|ing)|implement(?:ing)?|creat(?:e|es|ing)|"
         r"produc(?:e|es|ing)|develop(?:ing)?|construct(?:ing)?|design(?:ing)?|output|extract(?:ing)?|"
         r"prepar(?:e|ing)|find(?:ing)?|collect(?:ing)?|"
         r"созда\w*|напиш\w*|напис\w*|постро\w*|реализ\w*|сдела\w*|сгенерир\w*|генерир\w*|"
         r"разработ\w*|спроектир\w*|подготов\w*|составь|состав\w*|извлек\w*|найд\w*|собер\w*)\b")
_PURPOSE = r"(?:\bfor\b|\bдля\b|\bto\b|\bso that\b|чтобы|in order|used (?:later )?to|suitable)\s*$"
_OBJ_STOP = re.compile(r"[,.;:!?]|\s(?:for|to|that|so|from|using|with|suitable|which|для|чтобы|из|на основе|по)\s", re.I)
_INPUT_LINE = re.compile(r"read-?only|\binputs?\b|\binput\s+[a-z]\b|attached|\byou have\b|\bgiven\b|"
                         r"на вход|входн|вложен|прилож\w* файл", re.I)
_STAGE_HEAD = re.compile(r"^#{1,3}\s*(?:(?:prompt|промпт|stage|этап)\s*\d+|\d+\.)", re.I | re.M)
_PROMPT_HEAD = re.compile(r"^(?:#{1,3}\s*)?(?:prompt|промпт|stage|этап)\s*\d+\s*[.:]?", re.I | re.M)
_ZONE_LINE = re.compile(r"^\s*(?:\*\*)?(?:purpose|назначение|goal|цель|task|задача)\b|^\s*you are\b|"
                        r"^\s*ты\s|your (?:task|job|only job)|(?:ваша|твоя)(?: текущая)? задача|^\s*###?\s*artifact\s+[a-z]\b", re.I)


def _objects(line):
    """Text right after each production verb (its object), cut at punctuation / purpose words;
    verbs preceded by a purpose marker ("for building a lemmatizer", "для разработки ...") skip."""
    out = []
    for m in re.finditer(_VERB, line, re.I):
        if re.search(_PURPOSE, line[max(0, m.start() - 24):m.start()], re.I):
            continue
        rest = line[m.end():m.end() + 90]
        stop = _OBJ_STOP.search(rest)
        out.append(rest[:stop.start()] if stop else rest)
    return out


def _segment_kinds(title, zone_lines, body_lines):
    """-> (artifact kinds in order, lemma?, stage, evidence list) for ONE stage of a prompt."""
    ev, kinds, lemma, stage = [], [], False, None
    core = re.split(r"\s(?:for|для|so that|чтобы|suitable)\s", title, maxsplit=1, flags=re.I)[0]
    zone = " ".join([title] + zone_lines)
    # 1) stage prompts: evaluation of / refinement from an existing lemmatizer's results.
    #    A title that itself orders a deliverable ("Build gold use-cases (development + holdout)")
    #    is never a stage prompt.
    produces = any(re.search(_N_LEM, o, re.I) or any(re.search(rx, o, re.I) for _, rx in _NOUNS)
                   for o in _objects(core))
    if produces:
        pass
    elif re.search(_REFINE, core, re.I) and re.search(_STAGE_CTX, zone, re.I):
        stage = "refinement"   # checked first: a refinement prompt names the evaluation report it reads
    elif re.search(_EVAL, core, re.I) and re.search(_STAGE_CTX, zone, re.I):
        stage = "evaluation"
    elif not core.strip() or core.strip().startswith(("You are", "Ты ")):
        role = " ".join([title] + zone_lines[:3])
        if re.search(r"diagnos\w+ engineer|analy[sz]e the (?:\w+ )?(?:evaluation|error) report|implement[^.]{0,40}fix", role, re.I):
            stage = "refinement"
        elif re.search(r"evaluation engineer|qa auditor|perform an?\b[^.]{0,40}evaluat", role, re.I):
            stage = "evaluation"
    if stage:
        ev.append(f"{stage} stage: '{title[:70]}'")
        return kinds, False, stage, ev
    # 2) artifacts named in the title (purpose clause cut off)
    def note(kind, where):
        if kind not in kinds:
            kinds.append(kind)
            ev.append(f"{kind}: {where}")
    if re.search(_N_LEM, core, re.I) and not re.search(_N_UC, core, re.I):
        lemma = True; ev.append(f"lemmatizer: title '{title[:70]}'")
    for k, rx in _NOUNS:
        if re.search(rx, core, re.I):
            note(k, f"title '{title[:70]}'")
    # 3) objects of production verbs in deliverable lines (inputs ignored)
    for line in [title] + zone_lines + body_lines:
        if _INPUT_LINE.search(line):
            continue
        arts = [m.group(1) for m in re.finditer(r"\bartifact\s+[a-z]\s*[—–:-]+\s*([^;\n]{0,80})", line, re.I)]
        objs = arts + (_objects(line) if line is not title else [])
        for o in objs:
            if re.search(_N_LEM, o, re.I) and not re.search(_N_UC, o, re.I):
                if not lemma:
                    ev.append(f"lemmatizer: produces '{o.strip()[:60]}'")
                lemma = True
            for k, rx in _NOUNS:
                if re.search(rx, o, re.I):
                    note(k, f"produces '{o.strip()[:60]}'")
    return kinds, lemma, stage, ev


def detect_prompt_kind(prompt_basename: str, prompt_text: str) -> dict:
    """Decide what a prompt produces. Returns
       {"lemma": bool, "compare": 'ontology'|'usecases'|'rules'|None,
        "stage": 'evaluation'|'refinement'|None, "kind": human label, "reason": str}"""
    text = prompt_text or ""
    b = (prompt_basename or "").lower()
    heads = [m.start() for m in _STAGE_HEAD.finditer(text)]
    named = [m.start() for m in _PROMPT_HEAD.finditer(text)]
    if named:   # a file of "Prompt N" stages: numbered sections inside them are not stages
        heads = named
    bounds = [0] + [h for h in heads if h > 0] + [len(text)]
    segments = [text[a:z] for a, z in zip(bounds, bounds[1:]) if text[a:z].strip()]
    lemma, kinds, stages, ev = False, [], [], []
    for seg in segments:
        lines = [l.strip() for l in seg.splitlines() if l.strip()]
        if not lines:
            continue
        title = re.sub(r"^#+\s*|\*\*|`", "", lines[0]).strip()
        if re.search(r"\breport\b|отч[её]т", title, re.I) and not _objects(title):
            continue   # an embedded OUTPUT (e.g. "Prompt 4 report"), not an instruction stage
        zone = [re.sub(r"\*\*|`", "", l) for l in lines[1:40] if _ZONE_LINE.search(l)]
        if len(lines) > 1 and lines[0].startswith("#") and lines[1].lower().startswith(("you are", "ты ")):
            zone.insert(0, lines[1])
        body = [re.sub(r"\*\*|`", "", l) for l in lines[1:] if re.match(r"^\s*(?:[-*\d.)]+\s*)?" + _VERB, l, re.I)]
        if re.search(r"class\s+\w*Lemmatizer\b|def\s+lemmatize\b", seg) and not _INPUT_LINE.search(seg[:200]):
            body.append("implement Lemmatizer class")
        k, lm, st, e = _segment_kinds(title, zone, body)
        lemma = lemma or lm
        kinds += [x for x in k if x not in kinds]
        if st:
            stages.append(st)
        ev += e
    # 4) file name (weak signal, only when the text gave no artifact)
    if not kinds and not lemma and not stages:
        if re.search(r"onto", b):
            kinds.append("ontology"); ev.append("ontology: file name")
        elif re.search(r"use.?cases?|юзкейс", b):
            kinds.append("usecases"); ev.append("usecases: file name")
        elif re.search(r"lingrules|rules|\.lp$", b):
            kinds.append("rules"); ev.append("rules: file name")
        elif re.search(r"lemmatiz|лемматиз", b):
            lemma = True; ev.append("lemmatizer: file name")
    ev.sort(key=lambda e: (not e.startswith("lemmatizer"), e.startswith(("evaluation", "refinement"))))
    compare = kinds[0] if kinds else None
    if lemma and compare:
        label = f"lemmatizer + {compare}"
    elif lemma:
        label = "lemmatizer"
    elif compare:
        label = compare
    elif stages:
        label = f"{stages[0]} stage (consumes earlier artifacts)"
    else:
        label = "other"
    return {"lemma": lemma, "compare": compare, "stage": None if (lemma or compare) else (stages[0] if stages else None),
            "kind": label, "reason": "; ".join(ev[:4]) or "no deliverable recognised"}


def classify(prompt_basename: str, prompt_text: str):
    """'ontology' | 'rules' | 'usecases' | None: the non-lemmatizer artifact a prompt PRODUCES."""
    return detect_prompt_kind(prompt_basename, prompt_text)["compare"]