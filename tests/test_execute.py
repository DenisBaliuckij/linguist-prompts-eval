import os
import sys
import time

from lpeval.execute import run_one
from lpeval.manifest import Manifest

E = os.path.join(os.path.dirname(__file__), "fixtures", "exec")
PROMPT = {"path": "/p/x.md", "name": "x.md", "text": "t"}


def M(name, **kw):
    kw.setdefault("timeout", 20)
    return Manifest(name=name, path=os.path.join(E, name), needs_llm=False, applies_to=["*"],
                    command=[sys.executable, "run.py"], **kw)


def test_ok_outputs_paths_made_absolute(tmp_path):
    r = run_one(M("ok", consumes=["k"]), PROMPT, {"k": 7}, str(tmp_path), {})
    assert r.status == "ok" and r.summary == "fine" and r.metrics == {"m": 0.5}
    assert os.path.isabs(r.outputs["file"]) and open(r.outputs["file"]).read() == "x.md:7"
    assert r.outputs["n"] == 3 and "a log line" in r.log and r.findings[0]["text"] == "hi"


def test_bad_json_is_error(tmp_path):
    r = run_one(M("badjson"), PROMPT, {}, str(tmp_path), {})
    assert r.status == "error" and "JSON" in r.summary


def test_stdout_log_before_json_is_error(tmp_path):
    r = run_one(M("stdoutlog"), PROMPT, {}, str(tmp_path), {})
    assert r.status == "error" and "JSON" in r.summary


def test_nonzero_exit_is_error_with_stderr_tail(tmp_path):
    r = run_one(M("exit1"), PROMPT, {}, str(tmp_path), {})
    assert r.status == "error" and "exit 1" in r.summary and "boom" in r.summary


def test_timeout_kills_and_errors(tmp_path):
    t0 = time.time()
    r = run_one(M("sleep", timeout=1), PROMPT, {}, str(tmp_path), {})
    assert r.status == "error" and "timeout" in r.summary and time.time() - t0 < 5


def test_missing_env_is_skip(tmp_path, monkeypatch):
    monkeypatch.delenv("LPEVAL_TEST_NOPE", raising=False)
    r = run_one(M("needsenv", requires_env=["LPEVAL_TEST_NOPE"]), PROMPT, {}, str(tmp_path), {})
    assert r.status == "skip" and "LPEVAL_TEST_NOPE" in r.summary


def test_missing_input_is_skip(tmp_path):
    r = run_one(M("ok", consumes=["artifact.lemmatizer"]), PROMPT, {}, str(tmp_path), {})
    assert r.status == "skip" and "artifact.lemmatizer" in r.summary


def test_unknown_status_is_error(tmp_path):
    r = run_one(M("badstatus"), PROMPT, {}, str(tmp_path), {})
    assert r.status == "error" and "status" in r.summary


def test_fresh_workdir_per_run(tmp_path):
    a = run_one(M("ok"), PROMPT, {}, str(tmp_path), {}, run_tag="run1")
    b = run_one(M("ok"), PROMPT, {}, str(tmp_path), {}, run_tag="run2")
    assert os.path.dirname(a.outputs["file"]) != os.path.dirname(b.outputs["file"])
