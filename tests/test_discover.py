import os

import pytest

from lpeval.discover import check, discover
from lpeval.manifest import ManifestError, load_manifest

F = os.path.join(os.path.dirname(__file__), "fixtures", "evaluators")


def roots(name):
    return [os.path.join(F, name, "with-llm"), os.path.join(F, name, "without-llm")]


def test_loads_good_manifest():
    m = load_manifest(os.path.join(F, "good", "without-llm", "alpha"))
    assert m.name == "alpha" and m.needs_llm is False
    assert m.applies_to == ["lemmatizer"] and m.consumes == ["artifact.lemmatizer"]
    assert m.produces == ["quality"] and m.command == ["python3", "run.py"]
    assert m.timeout == 30 and m.requires_env == ["LP_UD_GOLD"] and m.repeat == 1


def test_defaults_and_star():
    m = load_manifest(os.path.join(F, "good", "with-llm", "beta"))
    assert m.applies_to == ["*"] and m.consumes == [] and m.timeout == 600


def test_repeat_env_form_accepted():
    m = load_manifest(os.path.join(F, "good", "with-llm", "beta"))
    assert m.repeat == "env:LP_RUNS" and m.select_best_by == ["lemma_accuracy"]


def test_needs_llm_must_match_folder():
    with pytest.raises(ManifestError, match="needs_llm"):
        load_manifest(os.path.join(F, "badfolder", "without-llm", "liar"))


def test_missing_command_is_error():
    with pytest.raises(ManifestError, match="command"):
        load_manifest(os.path.join(F, "nocmd", "without-llm", "x"))


def test_discover_sorted_and_clean():
    ms = discover(roots("good"))
    assert [m.name for m in ms] == ["alpha", "beta"]
    assert check(ms) == []


def test_duplicate_producer_reported():
    problems = check(discover(roots("dup")))
    assert any("same" in p and "p1" in p and "p2" in p for p in problems)


def test_cycle_reported():
    problems = check(discover(roots("cycle")))
    assert any("cycle" in p for p in problems)
