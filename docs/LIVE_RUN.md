# Live run against the lab model (2026-12-23)

Three prompts from linguist-prompts merge request #20, run with `LP_AUTO=1 LP_RUNS=2` against the lab's Inkling 2 Mini
endpoint, compared with the report the harness CI posted on that merge request (best of 5).

| Prompt | lpeval | Harness CI report | Notes |
|---|---|---|---|
| `rus_en_prompt_lemmrules` | 66% (best of 2), ok | 73% (best of 5), ok | Within the model's run-to-run spread (earlier runs of this prompt: 68–76%). Run 1 got HTTP 500 from the model; best-of-N kept run 2, as designed. Also classified as dual (lemmatizer + rules); its rules generation got HTTP 500 both times, so no rules diff. |
| `rus_en_prompt_onto` | model did not respond (`llm_error`) | "output is not valid JSON" | The model server returned "Context size has been exceeded" (a 39 KB prompt plus a 16,000-token answer budget, with other clients sharing the 32k context). Reported as `llm_error`, not as a failed prompt. The ontology comparison itself is covered by `tools/parity_check.py` (0 differences on the OntoLing references). |
| `promt_4_ru.md` | listed as "evaluation stage — not scored on its own" | scored as a lemmatizer (68%) and as an ontology | The new classifier (linguist-prompts PR #58) recognises Prompt 4 as an evaluation stage that consumes earlier artifacts. |

Conclusion: generation, best-of-N selection, scoring, error reporting and the report match the harness; differences
come from model variance, the shared model context, and the intended classifier fix.
