"""End-to-end: the real evaluator tree, a fake model, the CLI and the report."""
import json
import os
import subprocess
import sys

import pytest

from fake_llm import FakeLLM
from lpeval.cli import main

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = os.path.join(ROOT, "tests", "fixtures", "artifacts")
import test_type_detection as T  # noqa: E402  (prompt excerpts)

BODY = ('        f = form.lower()\n'
        '        if (f, upos) in self.lex:\n'
        '            return {"lemma": self.lex[(f, upos)], "rule": "lex", "confidence": "high", "reason": ""}\n'
        '        for suf, rep in (("ами", "а"), ("ы", "а"), ("ой", "а")):\n'
        '            if upos == "NOUN" and f.endswith(suf):\n'
        '                return {"lemma": f[:-len(suf)] + rep, "rule": suf, "confidence": "mid", "reason": ""}\n'
        '        return {"lemma": form, "rule": "id", "confidence": "ambiguous", "reason": ""}\n')


@pytest.fixture
def env(monkeypatch, tmp_path):
    f = FakeLLM()
    monkeypatch.setenv("LLM_URL", f.url)
    monkeypatch.setenv("LP_UD_GOLD", os.path.join(A, "ud"))
    monkeypatch.setenv("LINGUA_RULES", str(tmp_path / "no-lingua-rules"))
    for v in ("LP_AUTO", "UNILEMMA_URL", "LP_ONTO_REFS", "PROMPT_EVAL_MIN_ACCURACY"):
        monkeypatch.delenv(v, raising=False)
    yield f
    f.close()


def run(tmp_path, *args):
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    rc = main(["run", "--out", str(out), "--json", str(js), "--workdir", str(tmp_path / "w"), *args])
    return rc, out.read_text(encoding="utf-8"), json.loads(js.read_text(encoding="utf-8"))


def test_stage_prompt_skips_llm_and_is_listed(tmp_path, env):
    p = tmp_path / "promt_4_ru.md"
    p.write_text(T.PROMPT4_EN, encoding="utf-8")
    rc, md, js = run(tmp_path, str(p))
    assert not env.requests and rc == 0
    assert js["reports"][0]["status"] == "skipped" and js["reports"][0]["stage"] == "evaluation"
    assert "Not evaluated standalone" in md and "promt_4_ru.md" in md
    assert "How each prompt was classified" in md and "evaluation stage" in md
    assert "Lemmatizers — lemmatization success rate" not in md


def test_other_prompt_is_listed_not_failed(tmp_path, env):
    p = tmp_path / "prompt specialization"
    p.write_text(T.NOTES, encoding="utf-8")
    rc, md, js = run(tmp_path, str(p))
    assert not env.requests and rc == 0
    assert js["reports"][0]["status"] == "skipped" and js["reports"][0]["prompt_kind"] == "other"
    assert "no deliverable this pipeline can score" in md and "| other |" in md


def test_lemmatizer_prompt_end_to_end_best_of_2(tmp_path, env, monkeypatch):
    monkeypatch.setenv("LP_RUNS", "2")
    env.replies = ['        return {"lemma": form}\n', BODY]   # run 1 identity, run 2 real rules
    p = tmp_path / "Лемматизатор.md"                            # Cyrillic file name
    p.write_text("Write a Python lemmatizer for Russian. ISO 639-3: rus\n", encoding="utf-8")
    rc, md, js = run(tmp_path, str(p))
    r = js["reports"][0]
    assert len(env.requests) == 2 and r["runs"] == 2 and r["acc_runs"][0] < r["acc_runs"][1]
    assert r["quality"]["accuracy"] == r["acc_best"] and r["status"] == "ok" and rc == 0
    assert "| Лемматизатор.md | rus |" in md and "(best of 2)" in md


def test_no_llm_with_user_lemmatizer(tmp_path, env):
    p = tmp_path / "prompt.md"
    p.write_text("Write a Python lemmatizer for Russian. ISO 639-3: rus\n", encoding="utf-8")
    rc, md, js = run(tmp_path, "--no-llm", "--artifact", "lemmatizer=" + os.path.join(A, "rus_lemmatizer.py"), str(p))
    assert not env.requests
    r = js["reports"][0]
    assert r["status"] == "ok" and r["quality"]["accuracy"] > 0.5 and "generate-lemmatizer" not in js["evaluators"]["prompt.md"]


def test_no_llm_without_artifact_reports_needs_work_not_crash(tmp_path, env):
    p = tmp_path / "prompt.md"
    p.write_text("Write a Python lemmatizer for Russian. ISO 639-3: rus\n", encoding="utf-8")
    rc, md, js = run(tmp_path, "--no-llm", str(p))
    assert rc == 1 and js["reports"][0]["status"] == "needs_work" and not env.requests


def test_llm_down_is_llm_error(tmp_path, env):
    env.replies = [500]
    p = tmp_path / "prompt.md"
    p.write_text("Write a Python lemmatizer for Russian. ISO 639-3: rus\n", encoding="utf-8")
    rc, md, js = run(tmp_path, str(p))
    assert js["reports"][0]["status"] == "llm_error" and rc == 1 and "model did not respond" in md


def test_check_is_clean_on_real_tree(capsys):
    assert main(["check"]) == 0


def test_list_shows_both_folders(capsys):
    assert main(["list"]) == 0
    out = capsys.readouterr().out
    assert "generate-lemmatizer" in out and "with-llm" in out and "lemma-accuracy" in out and "without-llm" in out


def test_python_m_entry_point():
    r = subprocess.run([sys.executable, "-m", "lpeval", "check"], cwd=ROOT, capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": os.path.join(ROOT, "lib") + os.pathsep + ROOT})
    assert r.returncode == 0, r.stderr
