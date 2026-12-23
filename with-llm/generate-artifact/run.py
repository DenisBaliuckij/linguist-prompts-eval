"""Prompt -> model -> ontology / rules / use-case artifact (harness: plain call_llm, no prefill)."""
import os

from lpeval_common import llm
from lpeval_common.contract import emit, read_input

req = read_input()
p = req["prompt"]
kind = next((k for k in p.get("kinds") or [] if k in ("ontology", "rules", "usecases")), None)
if kind is None:
    emit("skip", summary="the prompt produces no ontology / rules / use-case artifact")
try:
    out = llm.call_llm(p["text"], code_prefill=False)
except llm.LLMError as e:
    emit("error", summary=f"llm_error: {e}"[:300])
with open(os.path.join(req["workdir"], kind + ".md"), "w", encoding="utf-8") as f:
    f.write(out)
emit("ok", outputs={"artifact." + kind: kind + ".md"}, metrics={"llm_chars": float(len(out))},
     summary=f"{kind}: {len(out)} chars")
