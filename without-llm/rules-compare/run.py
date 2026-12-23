"""Conformance of the produced rule set vs the reference already in the lab (harness _run_compare)."""
from lpeval_common import compare
from lpeval_common.contract import emit, prompts_repo, read_input, read_text

req = read_input()
p = req["prompt"]
text = read_text(req["inputs"]["artifact.rules"])
import os
cmp = compare.compare_rules(text, p.get("iso"), os.environ.get("LINGUA_RULES", "/lingua-rules"))
cmp.setdefault("kind", "rules")
findings = [{"severity": "warning", "text": "wrong: " + w} for w in cmp.get("wrong") or []] + \
           [{"severity": "warning", "text": "missing: " + m} for m in cmp.get("missing") or []]
ok = bool(cmp.get("ok"))
emit("ok" if ok else "fail", outputs={"compare_rules": cmp}, metrics={"conformance_ok": 1.0 if ok else 0.0},
     findings=findings, summary=("conforms" if ok else f"{len(findings)} item(s) missing or wrong") + f" vs {cmp.get('target') or '-'}")
