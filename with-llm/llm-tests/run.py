"""LLM-assisted Clingo driver test (harness test_lemmatizer), only for valid Clingo output."""
import json

from lpeval_common import llm, quality_eval
from lpeval_common.contract import emit, read_input

req = read_input()
blocks = json.load(open(req["inputs"]["artifact.code_blocks"], encoding="utf-8"))
c = req["inputs"]["clingo"] or {}
if not (blocks and c.get("clingo_failed", 0) == 0):
    emit("skip", outputs={"test": {"ran": False, "accuracy": None, "detail": "skipped (no valid lemmatizer)"}},
         summary="skipped (no valid lemmatizer)")
t = quality_eval.test_lemmatizer(blocks, req["prompt"].get("iso"), llm.llm_json)
metrics = {"llm_test_accuracy": t["accuracy"]} if t.get("accuracy") is not None else {}
emit("ok" if t.get("ran") else "fail", outputs={"test": t}, metrics=metrics,
     summary=t.get("detail") or f"{t.get('passed')}/{t.get('total')} driver cases pass")
