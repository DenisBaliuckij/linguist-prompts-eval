import os

from lpeval.discover import discover
from lpeval.pipeline import evaluate_prompt

P = os.path.join(os.path.dirname(__file__), "fixtures", "pipe")
MS = discover([os.path.join(P, "with-llm"), os.path.join(P, "without-llm")])


def prompt(tmp_path, text, name="p.md"):
    f = tmp_path / name
    f.write_text(text, encoding="utf-8")
    return str(f)


def cfg(tmp_path, **kw):
    c = {"workroot": str(tmp_path / "work"), "no_llm": False, "artifacts": {}}
    c.update(kw)
    return c


def test_classify_gates_selection(tmp_path, monkeypatch):
    monkeypatch.setenv("LPEVAL_TEST_COUNTER", str(tmp_path / "c"))
    ev = evaluate_prompt(prompt(tmp_path, "KIND=ontology"), MS, cfg(tmp_path))
    assert ev["prompt"]["kinds"] == ["ontology"] and ev["prompt"]["iso"] == "rus"
    assert set(ev["results"]) == {"classify", "always"}
    assert ev["results"]["always"].summary == "ontology"


def test_stage_prompt_runs_nothing_else(tmp_path):
    ev = evaluate_prompt(prompt(tmp_path, "KIND=lemmatizer STAGE"), MS, cfg(tmp_path))
    assert set(ev["results"]) == {"classify"} and ev["prompt"]["stage"] == "evaluation"


def test_best_of_n_keeps_best_chain(tmp_path, monkeypatch):
    monkeypatch.setenv("LPEVAL_TEST_COUNTER", str(tmp_path / "c"))
    monkeypatch.setenv("LP_RUNS", "3")
    ev = evaluate_prompt(prompt(tmp_path, "KIND=lemmatizer"), MS, cfg(tmp_path))
    assert ev["results"]["score"].metrics["acc"] == 0.9 and ev["results"]["score"].status == "ok"
    runs = ev["runs"]["gen"]
    assert [r["score"].metrics["acc"] for r in runs] == [0.2, 0.9, 0.5]
    assert ev["results"]["score"].summary == "rus"  # classify's prompt fields reach downstream evaluators


def test_all_runs_error_is_reported_not_crashing(tmp_path, monkeypatch):
    monkeypatch.setenv("LP_RUNS", "2")
    ev = evaluate_prompt(prompt(tmp_path, "KIND=broken"), MS, cfg(tmp_path))
    assert ev["results"]["badgen"].status == "error" and len(ev["runs"]["badgen"]) == 2


def test_user_artifact_feeds_consumer_without_llm(tmp_path):
    art = tmp_path / "mine.txt"
    art.write_text("0.75", encoding="utf-8")
    ev = evaluate_prompt(prompt(tmp_path, "nothing here"), MS,
                         cfg(tmp_path, no_llm=True, artifacts={"lemmatizer": str(art)}))
    assert "gen" not in ev["results"]
    assert ev["prompt"]["kinds"] == ["lemmatizer"]
    assert ev["results"]["score"].metrics["acc"] == 0.75
