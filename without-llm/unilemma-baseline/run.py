"""unilemma baseline on the gold lemma-accuracy used (harness unilemma_baseline)."""
import json

from lpeval_common import quality_eval
from lpeval_common.contract import emit, read_input

req = read_input()
gold = json.load(open(req["inputs"]["gold"], encoding="utf-8"))
u = quality_eval.unilemma_baseline(req["prompt"].get("iso"), gold)
if u is None:
    emit("skip", summary="unilemma did not answer")
emit("ok", outputs={"unilemma": u}, metrics={"unilemma_accuracy": u["acc"]},
     summary=f"unilemma {int(round(u['acc'] * 100))}% on {u['n']}")
