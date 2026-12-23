"""Lemmatization success rate of a produced lemmatizer (harness run_quality)."""
import os

from lpeval_common import quality_eval
from lpeval_common.contract import emit, read_input, read_text, write_json

req = read_input()
iso = req["prompt"].get("iso")
code = read_text(req["inputs"]["artifact.lemmatizer"])
q = quality_eval.run_quality(code, iso)
gold = q.pop("gold", None)
outputs = {"quality": q}
if gold:
    outputs["gold"] = write_json(req["workdir"], "gold.json", gold)
acc = q.get("accuracy")
if not iso:
    emit("skip", outputs=outputs, summary="no ISO: the prompt names no language")
if acc is None:
    emit("fail", outputs=outputs, summary=(q.get("detail") or "not measurable")[:200])
min_acc = float(os.environ.get("PROMPT_EVAL_MIN_ACCURACY", "0") or 0)
ident = q.get("identity_baseline")
ok = acc >= min_acc if min_acc > 0 else (acc >= ident + 0.05 if ident is not None else acc > 0)
emit("ok" if ok else "fail", outputs=outputs, metrics={"lemma_accuracy": acc},
     summary=f"{int(round(acc * 100))}% on {q.get('n', 0)} gold tokens")
