import json
import os

import pytest

from fake_llm import FakeLLM
from lpeval.execute import run_one
from lpeval.manifest import load_manifest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WL = os.path.join(ROOT, "with-llm")
BODY = '        return {"lemma": form, "rule": "id", "confidence": "ambiguous", "reason": ""}\n'


@pytest.fixture
def llm(monkeypatch):
    f = FakeLLM()
    monkeypatch.setenv("LLM_URL", f.url)
    monkeypatch.delenv("LP_AUTO", raising=False)
    yield f
    f.close()


def ev(name):
    return load_manifest(os.path.join(WL, name))


def P(text, iso="rus", kinds=("lemmatizer",)):
    return {"path": "/x/p.md", "name": "p.md", "text": text, "iso": iso, "kinds": list(kinds)}


def test_generate_lemmatizer_prefill_request_and_salvage(tmp_path, llm):
    llm.replies = [BODY]  # server does NOT echo the prefill: only the method body comes back
    r = run_one(ev("generate-lemmatizer"), P("Write a lemmatizer"), {}, str(tmp_path), {})
    assert r.status == "ok"
    req = llm.requests[0]
    assert req["messages"][-1]["role"] == "assistant" and "class Lemmatizer" in req["messages"][-1]["content"]
    assert req["stop"] == ["\n```"] and req["frequency_penalty"] == 0.1 and "reasoning_effort" not in req
    out = open(r.outputs["artifact.lemmatizer"], encoding="utf-8").read()
    assert out.startswith("```python\n") and "class Lemmatizer" in out and "return {\"lemma\": form" in out
    assert json.load(open(r.outputs["artifact.code_blocks"], encoding="utf-8"))[0].startswith("import re")


def test_preamble_only_in_autonomous_mode(tmp_path, llm, monkeypatch):
    llm.replies = [BODY, BODY]
    run_one(ev("generate-lemmatizer"), P("PROMPT"), {}, str(tmp_path), {}, run_tag="a")
    assert llm.requests[0]["messages"][1]["content"] == "PROMPT"
    monkeypatch.setenv("LP_AUTO", "1")
    run_one(ev("generate-lemmatizer"), P("PROMPT"), {}, str(tmp_path), {}, run_tag="b")
    sent = llm.requests[1]["messages"][1]["content"]
    assert sent.startswith("## AUTONOMOUS EVALUATION WRAPPER") and sent.endswith("PROMPT") and "ISO 639-3: rus" in sent


def test_http_error_is_error_status(tmp_path, llm):
    llm.replies = [500]
    r = run_one(ev("generate-lemmatizer"), P("x"), {}, str(tmp_path), {})
    assert r.status == "error" and r.summary.startswith("llm_error")


def test_generate_artifact_plain_call(tmp_path, llm):
    llm.replies = ['```json\n{"meta": {}}\n```']
    r = run_one(ev("generate-artifact"), P("Build an ontology", kinds=["ontology"]), {}, str(tmp_path), {})
    assert r.status == "ok" and set(r.outputs) == {"artifact.ontology"}
    assert len(llm.requests[0]["messages"]) == 2 and "stop" not in llm.requests[0]
    assert "{\"meta\": {}}" in open(r.outputs["artifact.ontology"], encoding="utf-8").read()


def test_llm_tests_skip_without_valid_blocks(tmp_path, llm):
    b = tmp_path / "b.json"
    b.write_text(json.dumps(["x"]), encoding="utf-8")
    r = run_one(ev("llm-tests"), P("x"), {"artifact.code_blocks": str(b),
                                          "clingo": {"lp_blocks": 1, "clingo_parsed": 0, "clingo_failed": 1}},
                str(tmp_path), {})
    assert r.status == "skip" and r.outputs["test"]["detail"] == "skipped (no valid lemmatizer)" and not llm.requests


def test_llm_tests_scores_drivers(tmp_path, llm):
    pytest.importorskip("clingo")
    lp = 'lemma(F) :- form(F).'
    b = tmp_path / "b.json"
    b.write_text(json.dumps([lp]), encoding="utf-8")
    cases = {"cases": [{"form": "дом", "lemma": "дом", "program": lp + '\nform("дом").\n#show lemma/1.'},
                       {"form": "дома", "lemma": "дом", "program": lp + '\nform("дома").\n#show lemma/1.'}]}
    llm.replies = [json.dumps(cases, ensure_ascii=False)]
    r = run_one(ev("llm-tests"), P("x"), {"artifact.code_blocks": str(b),
                                          "clingo": {"lp_blocks": 1, "clingo_parsed": 1, "clingo_failed": 0}},
                str(tmp_path), {})
    t = r.outputs["test"]
    assert t["total"] == 2 and t["passed"] == 1 and t["accuracy"] == 0.5 and r.metrics["llm_test_accuracy"] == 0.5
