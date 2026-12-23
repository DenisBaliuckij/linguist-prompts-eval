"""Prompt type by its deliverable + target language (harness score_prompt, lines on detection/ISO)."""
from lpeval_common import legacy, ud
from lpeval_common.contract import emit, read_input

req = read_input()
p = req["prompt"]
text, name = p["text"], p["name"]
m = legacy.ISO_HINT.search(text)
iso = m.group(1) if m else None
iso_src = "prompt" if iso else ""
det = legacy.detect(name, text)
is_lemma, compare_kind = det["lemma"], det["compare"]
if not iso and ud.lp_auto():
    iso = ud.iso_from_path(p["path"])
    iso_src = "path" if iso else ""
if not iso and ud.lp_auto() and is_lemma:
    iso = ud.general_demo_iso()
    iso_src = "demo"
kinds = (["lemmatizer"] if is_lemma else []) + ([compare_kind] if compare_kind else [])
prompt_kind = "lemmatizer" if is_lemma else (compare_kind or ("stage" if det["stage"] else "other"))
emit("ok", outputs={"prompt.kinds": kinds, "prompt.iso": iso, "prompt.iso_src": iso_src,
                    "prompt.stage": det["stage"], "prompt.detected_kind": det["kind"],
                    "prompt.reason": det["reason"], "prompt.prompt_kind": prompt_kind},
     summary=f"{det['kind']} ({iso or 'no ISO'})")
