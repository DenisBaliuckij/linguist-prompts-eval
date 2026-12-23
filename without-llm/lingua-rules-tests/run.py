"""`lingua-rules test <iso>` when lingua-rules (LINGUA_RULES) covers the language."""
from lpeval_common import quality_eval
from lpeval_common.contract import emit, read_input

req = read_input()
r = quality_eval.lingua_rules_tests(req["prompt"].get("iso"))
status = "skip" if r.get("passed") is None else ("ok" if r["passed"] else "fail")
emit(status, outputs={"lingua_rules": r}, summary=(r.get("summary") or r.get("detail") or "")[:200])
