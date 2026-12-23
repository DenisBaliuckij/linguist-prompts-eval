# Design

## Why

The prompt evaluation of [linguist-prompts](https://github.com/DenisBaliuckij/linguist-prompts) started as three
scripts wired by hand into one pipeline. This repository turns it into a **runner plus evaluator scripts**:

- new checks are added by dropping a folder with a manifest and a script into `with-llm/` or `without-llm/`, without
  editing the pipeline;
- a linguist can score a lemmatizer, ontology or rule set they wrote by hand with no model and no GPU
  (`lpeval run --no-llm --artifact KIND=FILE`).

## Shape

```
lpeval/            runner: discover -> plan -> execute (best-of-N chains) -> report
lib/lpeval_common/ scoring code shared by the evaluator scripts (moved unchanged from the harness)
without-llm/       deterministic evaluators
with-llm/          evaluators that call the model
docs/CONTRACT.md   the evaluator contract (normative)
```

1. `without-llm/classify` runs first and sets the prompt's kinds (lemmatizer, ontology, rules, use cases), its
   language and whether it is an evaluation/refinement stage prompt (those are listed, not scored).
2. The runner selects the evaluators whose `applies_to` matches the kinds (only `without-llm/` with `--no-llm`) and
   orders them by the keys they consume and produce.
3. Each evaluator runs as its own process with a timeout: a generated lemmatizer that hangs or crashes affects only the
   evaluator that executes it.
4. An evaluator with `repeat: N` (the generators, `env:LP_RUNS`) runs N times together with everything downstream of
   it; the chain with the best `select_best_by` metric is kept, and all runs are reported (best / median / range).
5. The report adapter rebuilds the harness's per-prompt report and renders the same Markdown the harness posts on merge
   requests, with the same pass rule (identity baseline + 5 points, or `PROMPT_EVAL_MIN_ACCURACY`).

## Approaches considered

- **Subprocess scripts with manifests — chosen.** Isolation and a timeout per evaluator (we execute model-written
  code); evaluators in any language. Cost: a JSON contract to document.
- Python plugins loaded in-process — simplest, but one hung or broken evaluator stops the whole run.
- pytest as the runner — free filtering and reporting, but pass/fail fits scores and conformance lists poorly.

## Guarantees

- Same numbers as the harness on the same artifact: `tools/parity_check.py` compares both on real lemmatizers and
  ontologies (0 differences on Russian, Armenian and Arabic lemmatizers and the OntoLing references).
- Tests need no model and no network (a local fake OpenAI-compatible server stands in); CI runs Python 3.8 and 3.12.
- Nothing environment-specific is committed: model endpoint, gold data and reference folders come from environment
  variables (README).
