"""Clingo validity of the produced blocks (harness clingo_check over CODE_BLOCK blocks)."""
import json

from lpeval_common import quality_eval
from lpeval_common.contract import emit, read_input

req = read_input()
blocks = json.load(open(req["inputs"]["artifact.code_blocks"], encoding="utf-8"))
checks = [quality_eval.clingo_check(b) for b in blocks]
c = {"lp_blocks": len(blocks), "clingo_parsed": sum(1 for ok, _ in checks if ok),
     "clingo_failed": sum(1 for ok, _ in checks if ok is False)}
if blocks and all(ok is None for ok, _ in checks):
    emit("skip", outputs={"clingo": c}, summary="clingo is not installed")
status = "ok" if c["clingo_failed"] == 0 and c["clingo_parsed"] else "fail"
emit(status, outputs={"clingo": c}, metrics={k: float(v) for k, v in c.items()},
     summary=f"{c['clingo_parsed']}/{c['lp_blocks']} blocks parse and ground")
