"""Prompt -> model -> lemmatizer (harness _evaluate_once: call_llm(code_prefill=True), CODE_BLOCK blocks)."""
import json
import os

from lpeval_common import legacy, llm, ud
from lpeval_common.contract import emit, read_input

req = read_input()
p = req["prompt"]
send = p["text"]
if ud.lp_auto() and p.get("iso"):
    send = llm.autonomous_preamble(p["iso"]) + send
try:
    out = llm.call_llm(send, code_prefill=True)
except llm.LLMError as e:
    emit("error", summary=f"llm_error: {e}"[:300])
wd = req["workdir"]
with open(os.path.join(wd, "output.md"), "w", encoding="utf-8") as f:
    f.write(out)
blocks = [b.strip() for b in legacy.CODE_BLOCK.findall(out) if b.strip()]
with open(os.path.join(wd, "code_blocks.json"), "w", encoding="utf-8") as f:
    json.dump(blocks, f, ensure_ascii=False)
emit("ok", outputs={"artifact.lemmatizer": "output.md", "artifact.output": "output.md",
                    "artifact.code_blocks": "code_blocks.json"},
     metrics={"llm_chars": float(len(out)), "code_blocks": float(len(blocks))},
     summary=f"{len(out)} chars, {len(blocks)} code block(s)")
