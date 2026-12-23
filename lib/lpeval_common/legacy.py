"""Report rendering and small helpers moved verbatim from linguist-prompts scripts/eval_prompt.py.

`to_markdown(reports)` takes the harness's per-prompt report dicts (lpeval.report.to_legacy builds
them from evaluator results) and renders the same Markdown the harness posts on merge requests.
"""
from __future__ import annotations

import os
import re

from . import compare as eval_compare

# Fenced code blocks in ANY language (python / json / clingo ...).
CODE_BLOCK = re.compile(r"```[A-Za-z0-9_+.-]*[ \t]*\n(.*?)```", re.DOTALL)
ISO_HINT = re.compile(r"ISO\s*639-3[:\s]*([a-z]{3})", re.IGNORECASE)


def norm(s: str) -> str:
    return re.sub(r"\s+", "", (s or "").strip().lower())


def rubric_signals(prompt_text: str) -> dict:
    t = prompt_text.lower()
    return {
        "asp_clingo": any(k in t for k in ("clingo", "asp", "@suffix", "form(")),
        "data_logic_separation": any(k in t for k in ("tsv", "dataset", "datasets", "exceptions")),
        "sanctioned_helpers": any(k in t for k in ("@suffix", "@prefix", "@strip_suffix_add", "@affix")),
        "negative_constraints": ("parse" in t and ("reject" in t or "valid" in t)),
    }


def needs_attachments(code: str):
    """Data files the produced lemmatizer loads but the harness did not supply.
    A stage-3 prompt builds its lemmatizer FROM an ontology + development set
    (produced in earlier stages); fed the raw prompt alone, the lemmatizer has no
    lexicon and returns forms unchanged -> a ~0% that means 'no data', not 'bad
    prompt'. development.tsv IS provided by the scorer, so it is excluded."""
    refs = sorted(set(re.findall(r'["\']([\w./-]+\.(?:json|ya?ml|tsv|csv))["\']', code or "")))
    return [f for f in refs if os.path.basename(f) != "development.tsv"]


def attach_note(res: dict, needs) -> None:
    if needs and (res.get("accuracy") or 0) < 0.1:
        res["requires_attachments"] = needs
        res["detail"] = (res.get("detail", "") +
                         f" — NOTE: this lemmatizer expects attached data ({', '.join(needs[:3])}) "
                         "the harness did not provide (stage-3 prompt run standalone); supply the "
                         "earlier stages' ontology/development files to score the prompt fairly")


def _detect(basename: str, prompt_text: str) -> dict:
    """What the prompt PRODUCES (see eval_compare.detect_prompt_kind): lemmatizer and/or an
    ontology/use-case/rules artifact, or an evaluation/refinement STAGE prompt."""
    if eval_compare is None:
        lem = bool(re.search(r"lemmatiz|лемматиз", prompt_text, re.I))
        return {"lemma": lem, "compare": None, "stage": None, "kind": "lemmatizer" if lem else "other",
                "reason": "comparator module unavailable: keyword fallback"}
    return eval_compare.detect_prompt_kind(basename, prompt_text)


def _classify_prompt(basename: str, prompt_text: str):
    """(is_lemma, compare_kind) -- kept for callers/tests; the two axes are independent:
    is_lemma = the prompt asks for a runnable lemmatizer; compare_kind = the ontology /
    use-case / rules artifact it also produces (DUAL when both)."""
    d = _detect(basename, prompt_text)
    return d["lemma"], d["compare"]


def diagnose(rep: dict):
    """Expand a needs_work verdict into explicit, gated criteria. The FIRST failing
    gate is the blocker; each gate carries what is wrong and what to change.
    Returns (criteria, what_wrong, what_to_change)."""
    iso = rep.get("iso")
    q = rep.get("quality") or {}
    blocks = rep.get("lp_blocks", 0) or 0
    produced = blocks > 0 and "no Python lemmatizer" not in (q.get("detail") or "")
    needs = q.get("requires_attachments")
    ran = bool(q.get("ran"))
    acc = q.get("accuracy")
    clingo_ok = (rep.get("clingo_parsed", 0) or 0) > 0 and (rep.get("clingo_failed", 0) or 0) == 0
    env_min = float(os.environ.get("PROMPT_EVAL_MIN_ACCURACY", "0") or 0)
    ident = q.get("identity_baseline")
    # The pass bar: an explicit floor if set, else "beat the identity baseline + 5pts"
    # (the lemmatizer must do better than returning the form unchanged).
    min_acc = env_min if env_min > 0 else ((ident + 0.05) if ident is not None else 0.5)
    bar_label = (f">={int(min_acc*100)}%" if env_min > 0 or ident is None
                 else f">{int(ident*100)}% identity baseline")
    gates = [
        ("model responded", rep.get("status") != "llm_error",
         "the LLM call errored or timed out",
         "re-run on an idle endpoint (no catalog contention) or raise the timeout"),
        ("produced a lemmatizer", produced,
         "the output is an ontology / use-case set / prose, not a runnable lemmatizer",
         "not a lemmatizer-generation prompt — score it against its own deliverable (ontology / use-case quality), "
         "or use a prompt that actually asks for a lemmatizer"),
        ("declared a target language", bool(iso),
         "the prompt names no language (it is a reusable template)",
         "fill in the language, or infer the ISO from the MR's languages/<lang>/ folder"),
        ("self-contained (no missing data)", not needs,
         (f"the lemmatizer needs attached data it was not given: {', '.join(needs[:3])}" if needs else ""),
         "run the full multi-stage pipeline: supply the stage-1/2 ontology + development set as inputs"),
        ("executed against gold", ran or clingo_ok,
         "could not be run against gold (no gold for the language, or a runtime/API error)",
         "stage a UD treebank (LP_UD_GOLD/<iso>.conllu) and fix any runtime/API mismatch"),
        (f"lemmatizes correctly ({bar_label})", (acc is not None and acc >= min_acc),
         (f"accuracy {int((acc or 0)*100)}% does not clear the {bar_label} bar" if acc is not None else "accuracy not measurable"),
         "improve rule coverage and the lexicon, or supply the development lexicon the prompt expects"),
    ]
    crit = [{"name": n, "ok": bool(okx), "issue": iss, "fix": fx} for (n, okx, iss, fx) in gates]
    fail = next((c for c in crit if not c["ok"]), None)
    return crit, (fail["issue"] if fail else ""), (fail["fix"] if fail else "")


def _pct(x):
    return f"{int(round(x * 100))}%" if x is not None else "—"


def _lemma_reason(r: dict) -> str:
    """One short phrase why a lemmatizer prompt did not pass (for the failure line)."""
    if r.get("status") == "llm_error":
        return "model did not respond (llm_error/timeout)"
    q = r.get("quality") or {}
    if q.get("accuracy") is None:
        return (q.get("detail") or r.get("what_wrong") or "not measurable (no runnable lemmatizer or no gold)")[:160]
    return (r.get("what_wrong") or q.get("detail") or "below the pass bar")[:160]


def _lemma_section(reports):
    lines = ["### Lemmatizers — lemmatization success rate", "",
             "| Prompt | ISO | Success rate | Status |", "|---|---|---|---|"]
    for r in sorted(reports, key=lambda r: ((r.get("quality") or {}).get("accuracy") is None,
                                            -((r.get("quality") or {}).get("accuracy") or 0))):
        q = r.get("quality") or {}
        acc = q.get("accuracy")
        cell = _pct(acc)
        if acc is not None and r.get("runs", 1) > 1:
            cell += f" (best of {r['runs']})"
        status = "✅ ok" if r.get("status") == "ok" else "❌ needs work"
        lines.append(f"| {r['prompt']} | {r.get('iso') or '?'} | {cell} | {status} |")
    fails = [r for r in reports if r.get("status") != "ok"]
    if fails:
        lines += ["", "**Why the ones marked “needs work” did not pass:**"]
        for r in fails:
            lines.append(f"- **{r['prompt']}** — {_lemma_reason(r)}")
    lines += ["", "_Success rate = the produced lemmatizer EXECUTED against held-out gold "
              "`form→lemma` cases (a UD test split, or inverted lingua-rules paradigms), "
              "standard token-level exact-match accuracy. The model fluctuates run-to-run, so "
              "each prompt is run `LP_RUNS` times and the best run is reported._"]
    return lines


def _compare_section(reports):
    lines = ["### Ontologies / rules — conformance vs. the reference on host", ""]
    for r in reports:
        kind = r.get("compare_kind") or r.get("prompt_kind", "other")
        cmp = r.get("compare") or {}
        iso = r.get("iso") or "?"
        tgt = cmp.get("target") or "—"
        if r.get("status") == "llm_error":
            lines.append(f"- **{r['prompt']}** ({iso}, {kind}) — model did not respond (llm_error/timeout)")
            continue
        head = f"- **{r['prompt']}** ({iso}, {kind}) vs {tgt}:"
        missing = cmp.get("missing") or []
        wrong = cmp.get("wrong") or []
        if not missing and not wrong:
            note = cmp.get("note")
            lines.append(head + (f" ℹ️ {note}" if note else " ✅ conforms — nothing missing or wrong"))
            continue
        lines.append(head)
        for w in wrong:
            lines.append(f"    - ⚠️ wrong: {w}")
        for m in missing:
            lines.append(f"    - ⚠️ missing: {m}")
    lines += ["", "_Shows only what is **missing or wrong** relative to what the lab already has "
              "on host: an ontology is diffed against its GOLD OntoLing reference instance when one "
              "exists (else the GOLD structural contract); rules are diffed against lingua-rules "
              "`rules/<iso>`. A conforming deliverable shows a single ✅ line. A prompt that "
              "also builds a runnable lemmatizer is additionally listed in the success-rate "
              "section above._"]
    return lines


def _type_section(reports):
    lines = ["### How each prompt was classified", "",
             "| Prompt | Detected type | Why |", "|---|---|---|"]
    for r in reports:
        why = (r.get("detected_reason") or "").replace("|", "\\|")
        lines.append(f"| {r['prompt']} | {r.get('detected_kind') or r.get('prompt_kind', '?')} | {why} |")
    lines += ["", "_The type comes from what the prompt asks the model to PRODUCE (its title, "
              "purpose/task lines and output declarations), not from artifacts it merely lists as "
              "inputs or names as a downstream goal. Evaluation / refinement stage prompts consume "
              "artifacts from earlier stages, so they are not run standalone._"]
    return lines


def to_markdown(reports):
    # A prompt appears in the lemmatizer section when it produces a lemmatizer, and in the
    # conformance section when it produces an ontology/rules/use-case artifact (it has a
    # `compare`). A DUAL prompt does both, so it is listed in BOTH sections.
    stages = [r for r in reports if r.get("status") == "skipped"]
    lemmas = [r for r in reports if r.get("prompt_kind") == "lemmatizer"]
    others = [r for r in reports if r.get("status") != "skipped"
              and (r.get("prompt_kind") != "lemmatizer" or r.get("compare"))]
    lines = ["## Prompt evaluation", ""]
    if lemmas:
        lines += _lemma_section(lemmas)
    if others:
        if lemmas:
            lines.append("")
        lines += _compare_section(others)
    if stages:
        if lemmas or others:
            lines.append("")
        lines += ["### Not evaluated standalone", ""]
        for r in stages:
            if r.get("stage") in ("evaluation", "refinement"):
                lines.append(f"- **{r['prompt']}** — {r.get('stage')} stage: needs the artifacts of the "
                             "earlier stages (lemmatizer, holdout set, error report); not scored on its own.")
            else:
                lines.append(f"- **{r['prompt']}** — no deliverable this pipeline can score (not a "
                             "lemmatizer / ontology / use-case / rules generator).")
    if reports:
        lines += [""] + _type_section(reports)
    return "\n".join(lines)




detect = _detect  # public name used by the classify evaluator
