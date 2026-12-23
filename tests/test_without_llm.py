import json
import os

import pytest

from lpeval.execute import run_one
from lpeval.manifest import load_manifest
from lpeval_common import compare, legacy, quality_eval

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = os.path.join(ROOT, "tests", "fixtures", "artifacts")
W = os.path.join(ROOT, "without-llm")


def ev(name):
    return load_manifest(os.path.join(W, name))


def P(text="", path="/x/p.md", **kw):
    d = {"path": path, "name": os.path.basename(path), "text": text}
    d.update(kw)
    return d


@pytest.fixture
def ud_env(monkeypatch):
    monkeypatch.setenv("LP_UD_GOLD", os.path.join(A, "ud"))
    monkeypatch.delenv("LP_AUTO", raising=False)
    monkeypatch.setenv("LINGUA_RULES", os.path.join(A, "no-lingua-rules"))


def test_classify_matches_detect_on_type_excerpts(tmp_path):
    import test_type_detection as T
    for name, text in [("promt_4_ru.md", T.PROMPT4_EN), ("promt_5_ru.md", T.PROMPT5_EN),
                       ("validation.md", T.VALIDATION5), ("notes.md", T.NOTES)]:
        r = run_one(ev("classify"), P(text, "/x/" + name), {}, str(tmp_path), {})
        d = legacy.detect(name, text)
        assert r.status == "ok"
        assert r.outputs["prompt.stage"] == d["stage"] and r.outputs["prompt.detected_kind"] == d["kind"]
        want = (["lemmatizer"] if d["lemma"] else []) + ([d["compare"]] if d["compare"] else [])
        assert r.outputs["prompt.kinds"] == want


def test_classify_iso_from_prompt_and_from_path(tmp_path, monkeypatch):
    r = run_one(ev("classify"), P("Lemmatizer. ISO 639-3: hye"), {}, str(tmp_path), {})
    assert r.outputs["prompt.iso"] == "hye" and r.outputs["prompt.iso_src"] == "prompt"
    monkeypatch.setenv("LP_AUTO", "1")
    path = os.path.join(A, "repo", "languages", "russian", "noiso.md")
    r = run_one(ev("classify"), P(open(path, encoding="utf-8").read(), path), {}, str(tmp_path), {})
    assert r.outputs["prompt.iso"] == "rus" and r.outputs["prompt.iso_src"] == "path"


def test_lemma_accuracy_parity_with_direct_call(tmp_path, ud_env):
    code_path = os.path.join(A, "rus_lemmatizer.py")
    r = run_one(ev("lemma-accuracy"), P(iso="rus"), {"artifact.lemmatizer": code_path}, str(tmp_path), {})
    direct = quality_eval.run_quality(open(code_path, encoding="utf-8").read(), "rus")
    direct.pop("gold")
    assert r.outputs["quality"] == direct
    assert r.metrics["lemma_accuracy"] == direct["accuracy"] and direct["accuracy"] > 0.5
    assert r.status == "ok" and len(json.load(open(r.outputs["gold"], encoding="utf-8"))) == 36


def test_lemma_accuracy_without_iso_is_skip(tmp_path, ud_env):
    r = run_one(ev("lemma-accuracy"), P(iso=None),
                {"artifact.lemmatizer": os.path.join(A, "rus_lemmatizer.py")}, str(tmp_path), {})
    assert r.status == "skip" and "ISO" in r.summary and r.outputs["quality"]["detail"] == "no ISO in prompt"


def test_looping_lemmatizer_times_out(tmp_path, ud_env):
    m = ev("lemma-accuracy")
    m.timeout = 2
    r = run_one(m, P(iso="rus"), {"artifact.lemmatizer": os.path.join(A, "loop_lemmatizer.py")}, str(tmp_path), {})
    assert r.status == "error" and "timeout" in r.summary


def test_clingo_validate_counts(tmp_path):
    blocks = tmp_path / "b.json"
    blocks.write_text(json.dumps(["lemma(F) :- form(F).", "class X: pass"]), encoding="utf-8")
    r = run_one(ev("clingo-validate"), P(), {"artifact.code_blocks": str(blocks)}, str(tmp_path), {})
    assert r.outputs["clingo"] == {"lp_blocks": 2, "clingo_parsed": 1, "clingo_failed": 1} and r.status == "fail"


def test_ontology_compare_parity(tmp_path, monkeypatch):
    monkeypatch.delenv("LP_ONTO_REFS", raising=False)
    monkeypatch.setenv("LP_PROMPTS_REPO", os.path.join(A, "repo"))
    out = os.path.join(A, "ontology_output.md")
    r = run_one(ev("ontology-compare"), P(iso="rus"), {"artifact.ontology": out}, str(tmp_path), {})
    direct = compare.compare_ontology(open(out, encoding="utf-8").read(), "rus", os.path.join(A, "repo"))
    direct.setdefault("kind", "ontology")
    assert r.outputs["compare_ontology"] == direct
    assert r.status == ("ok" if direct["ok"] else "fail") and r.metrics["conformance_ok"] in (0.0, 1.0)
    assert len(r.findings) == len(direct.get("missing") or []) + len(direct.get("wrong") or [])


def test_rubric_signals(tmp_path):
    t = "Use Clingo with @suffix helpers and TSV datasets; reject invalid parses."
    r = run_one(ev("rubric"), P(t), {}, str(tmp_path), {})
    assert r.outputs["signals"] == legacy.rubric_signals(t) and r.metrics["rubric_signals"] == 4.0


def test_unilemma_skips_without_url(tmp_path, monkeypatch):
    monkeypatch.delenv("UNILEMMA_URL", raising=False)
    g = tmp_path / "g.json"
    g.write_text("[]", encoding="utf-8")
    r = run_one(ev("unilemma-baseline"), P(iso="rus"), {"gold": str(g)}, str(tmp_path), {})
    assert r.status == "skip" and "UNILEMMA_URL" in r.summary


def test_lingua_rules_skip_when_language_absent(tmp_path, ud_env):
    r = run_one(ev("lingua-rules-tests"), P(iso="rus"), {}, str(tmp_path), {})
    assert r.status == "skip" and "no rules/tests" in r.outputs["lingua_rules"]["detail"]
