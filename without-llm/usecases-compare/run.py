"""Conformance of the produced use-case set vs the reference already in the lab (harness _run_compare)."""
from lpeval_common import compare
from lpeval_common.contract import emit, prompts_repo, read_input, read_text

req = read_input()
p = req["prompt"]
text = read_text(req["inputs"]["artifact.usecases"])
cmp = compare.compare_ontology(text, p.get("iso"), prompts_repo(p["path"]), apply_gold_contract=False)
cmp.setdefault("kind", "usecases")
findings = [{"severity": "warning", "text": "wrong: " + w} for w in cmp.get("wrong") or []] + \
           [{"severity": "warning", "text": "missing: " + m} for m in cmp.get("missing") or []]
ok = bool(cmp.get("ok"))
emit("ok" if ok else "fail", outputs={"compare_usecases": cmp}, metrics={"conformance_ok": 1.0 if ok else 0.0},
     findings=findings, summary=("conforms" if ok else f"{len(findings)} item(s) missing or wrong") + f" vs {cmp.get('target') or '-'}")
