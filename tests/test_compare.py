"""Tests for the simplified prompt-eval report: scripts/eval_compare.py (ontology/rules
conformance diff) and scripts/eval_prompt.to_markdown (lemmatizer success-rate table +
ontology/rules missing-or-wrong section). No network; fixture data only."""
from __future__ import annotations

import json

from lpeval_common import compare as EC  # noqa: E402
from lpeval_common import legacy as EP  # noqa: E402


# --- classify --------------------------------------------------------------------
def test_classify_kinds():
    assert EC.classify("building_ontology.md", "Create an ontology, GOLD OntoLing style") == "ontology"
    assert EC.classify("finding use-cases.md", "find use-cases for the language") == "usecases"
    assert EC.classify("gen_rules.md", "produce lingua-rules .lp grammar rule") == "rules"
    assert EC.classify("notes.md", "a general description") is None


# --- extract_json ----------------------------------------------------------------
def test_extract_json_fenced_and_bare():
    obj, raw = EC.extract_json('prose\n```json\n{"a": 1, "b": {"c": 2}}\n```\ntail')
    assert obj == {"a": 1, "b": {"c": 2}}
    obj2, _ = EC.extract_json('here {"x": [1,2,3]} there')
    assert obj2 == {"x": [1, 2, 3]}
    assert EC.extract_json("no json here")[0] is None


# --- ontology comparison ---------------------------------------------------------
REF = {
    "meta": {k: "x" for k in EC.META_REQUIRED},
    "Core_Foundations": {"Language": {"definition": "d"}},
    "Morphology": {"Noun": {"plural": "p"}},
    "Syntax": {"Word_Order": {"basic": "SOV"}},
    "Semantics": {"Reference": {"deixis": "y"}},
}


def _repo_with_reference(tmp_path):
    """A fake repo tree whose languages/testlang/ref.json is a bbo reference instance."""
    d = tmp_path / "languages" / "testlang"
    d.mkdir(parents=True)
    ref = dict(REF)
    ref["meta"] = dict(REF["meta"], iso_code="bbo")
    (d / "ref.json").write_text(json.dumps(ref, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(tmp_path)


def test_ontology_conforms_against_reference(tmp_path):
    repo = _repo_with_reference(tmp_path)
    ref = json.loads((tmp_path / "languages" / "testlang" / "ref.json").read_text(encoding="utf-8"))
    out = "```json\n" + json.dumps(ref, ensure_ascii=False, indent=2) + "\n```"
    res = EC.compare_ontology(out, "bbo", repo, apply_gold_contract=True)
    assert res["ok"] is True
    assert res["missing"] == [] and res["wrong"] == []


def test_ontology_missing_modules_and_nodes(tmp_path):
    repo = _repo_with_reference(tmp_path)
    ref = json.loads((tmp_path / "languages" / "testlang" / "ref.json").read_text(encoding="utf-8"))
    dropped = {k: v for k, v in ref.items() if k not in ("Syntax", "Semantics")}
    out = "```json\n" + json.dumps(dropped, ensure_ascii=False, indent=2) + "\n```"
    res = EC.compare_ontology(out, "bbo", repo, apply_gold_contract=True)
    assert res["ok"] is False
    assert any("Syntax" in m and "Semantics" in m for m in res["missing"])


def test_ontology_invalid_json_flagged(tmp_path):
    res = EC.compare_ontology("prose only, no json", "bbo", str(tmp_path), apply_gold_contract=True)
    assert res["ok"] is False
    assert any("not valid JSON" in w for w in res["wrong"])


def test_ontology_against_gold_template_on_host(tmp_path, monkeypatch):
    """With no per-language instance but a GOLD template present on a host ref dir
    (LP_ONTO_REFS), a produced ontology is diffed against the template's modules."""
    refs = tmp_path / "onto_refs"
    refs.mkdir()
    template = {
        "meta": {"title": "GOLD OntoLing"},  # no iso_code -> it is the template
        "Core_Foundations": {"Language": {}},
        "Morphology": {"Noun": {}},
        "Syntax": {"Word_Order": {}},
    }
    (refs / "OntoLing.json").write_text(json.dumps(template), encoding="utf-8")
    monkeypatch.setenv("LP_ONTO_REFS", str(refs))
    # produced ontology drops Syntax
    out = '```json\n{"meta": {"iso_code": "xyz"}, "Core_Foundations": {}, "Morphology": {}}\n```'
    res = EC.compare_ontology(out, "xyz", str(tmp_path), apply_gold_contract=True)
    assert "template" in res["target"].lower()
    assert any("Syntax" in m for m in res["missing"])


def test_ontology_gold_at_top_level_flagged(tmp_path):
    out = '```json\n{"meta": {}, "GOLD_Specific_Morphological_Classes": {}, "Morphology": {}}\n```'
    res = EC.compare_ontology(out, "nolang", str(tmp_path), apply_gold_contract=True)
    assert any("GOLD_" in w for w in res["wrong"])


# --- rules comparison ------------------------------------------------------------
def test_rules_missing_predicates(tmp_path):
    rules = tmp_path / "rules" / "hye"
    rules.mkdir(parents=True)
    (rules / "noun.lp").write_text("plural(X) :- noun(X).\ngenitive(Y).\n", encoding="utf-8")
    out = "```clingo\nplural(X) :- noun(X).\n```"  # missing `genitive`
    res = EC.compare_rules(out, "hye", str(tmp_path))
    assert res["ok"] is False
    assert any("genitive" in m for m in res["missing"])


def test_rules_no_reference_is_report_only(tmp_path):
    res = EC.compare_rules("```clingo\nlemma(X) :- form(X).\n```", "zzz", str(tmp_path))
    assert res["ok"] is True
    assert res["note"] and res["missing"] == [] and res["wrong"] == []


def test_rules_no_block():
    res = EC.compare_rules("no code here", "hye", "/whatever")
    assert res["ok"] is False
    assert any("no Clingo" in w for w in res["wrong"])


# --- report rendering ------------------------------------------------------------
def test_to_markdown_lemmatizer_only_success_rate():
    reports = [
        {"prompt": "a.md", "iso": "hye", "prompt_kind": "lemmatizer", "status": "ok",
         "runs": 3, "quality": {"accuracy": 0.80}},
        {"prompt": "b.md", "iso": "rus", "prompt_kind": "lemmatizer", "status": "needs_work",
         "runs": 1, "quality": {"accuracy": 0.41, "detail": "41/100"},
         "what_wrong": "below identity baseline"},
    ]
    md = EP.to_markdown(reports)
    assert "Lemmatizers — lemmatization success rate" in md
    assert "80% (best of 3)" in md and "41%" in md
    # the simplified table must NOT carry the old dense columns
    for col in ("LP blocks", "Clingo ok/fail", "Lex floor", "Rules-only", "Rubric", "Score"):
        assert col not in md
    assert "below identity baseline" in md  # failure reason shown


def test_to_markdown_ontology_section_missing_wrong():
    reports = [
        {"prompt": "onto.md", "iso": "bbo", "prompt_kind": "ontology", "status": "needs_work",
         "compare": {"target": "reference X", "ok": False,
                     "missing": ["top-level modules: Syntax"], "wrong": []}},
        {"prompt": "ok.md", "iso": "ton", "prompt_kind": "ontology", "status": "ok",
         "compare": {"target": "GOLD contract", "ok": True, "missing": [], "wrong": []}},
    ]
    md = EP.to_markdown(reports)
    assert "Ontologies / rules — conformance" in md
    assert "missing: top-level modules: Syntax" in md
    assert "conforms" in md


# --- _classify_prompt: (is_lemma, compare_kind), the two axes are independent -----------
def test_classify_prompt_ontology_mentioning_lemmatizer_is_compare_only():
    """An ontology prompt that merely NAMES a lemmatizer as its downstream goal gets the
    conformance diff only (is_lemma False), not a meaningless forced lemmatizer run."""
    text = ("Спроектировать расширенную ontology венгерского языка (Hungarian OntoLing), "
            "предназначенную для разработки rule-based лемматизатора. Формат: валидный JSON.")
    is_lemma, compare_kind = EP._classify_prompt("Промпты для онтологии.txt", text)
    assert is_lemma is False
    assert compare_kind == "ontology"


def test_classify_prompt_usecases_mentioning_lemmatizer_is_compare_only():
    is_lemma, compare_kind = EP._classify_prompt(
        "usecases.md", "Find use-cases for a лемматиз-based tool for this language.")
    assert is_lemma is False
    assert compare_kind == "usecases"


def test_classify_prompt_pure_lemmatizer_is_lemma():
    """No ontology/use-case/rules signal + asks for a lemmatizer -> lemmatizer path only."""
    is_lemma, compare_kind = EP._classify_prompt(
        "prompts.md", "Write a Python lemmatizer for Hungarian that strips suffixes.")
    assert is_lemma is True
    assert compare_kind is None


def test_classify_prompt_dual_is_both():
    """A prompt that BUILDS a runnable lemmatizer AND lingua-rules is DUAL: is_lemma True
    and compare_kind set, so the report scores it AND diffs its rules against host."""
    text = ("Build two artifacts, both derived from the same source: "
            "Artifact A — lingua-rules ASP rules for inflection in Clingo format; "
            "Artifact B — a Python lemmatizer that implements analysis (form -> lemma).")
    is_lemma, compare_kind = EP._classify_prompt("general_prompt_lemmatizer_and_lingrules", text)
    assert is_lemma is True
    assert compare_kind == "rules"


def test_classify_prompt_plain_is_other():
    """No lemmatizer signal and nothing classify can place -> not lemma, no compare."""
    is_lemma, compare_kind = EP._classify_prompt("notes.md", "Describe the phonology of Hungarian vowels.")
    assert is_lemma is False
    assert compare_kind is None


def test_to_markdown_dual_appears_in_both_sections():
    """A dual report (prompt_kind lemmatizer + a compare) is listed in the success-rate
    table AND the conformance section."""
    reports = [
        {"prompt": "dual.md", "iso": "rus", "prompt_kind": "lemmatizer", "status": "ok",
         "runs": 3, "quality": {"accuracy": 0.82},
         "compare_kind": "rules",
         "compare": {"target": "lingua-rules rules/rus", "ok": False,
                     "missing": ["predicate: genitive"], "wrong": []}},
    ]
    md = EP.to_markdown(reports)
    assert "Lemmatizers — lemmatization success rate" in md
    assert "82%" in md
    assert "Ontologies / rules — conformance" in md
    assert "lingua-rules rules/rus" in md
    assert "missing: predicate: genitive" in md
    # the dual prompt's name shows up in both sections
    assert md.count("dual.md") >= 2
    # the conformance line labels it by compare_kind (rules), not 'lemmatizer'
    assert "(rus, rules)" in md
