# Evaluator contract

An **evaluator** is a directory under `with-llm/` or `without-llm/` that holds an `evaluator.yaml` manifest and the
script the manifest names. The runner (`lpeval`) discovers every evaluator, picks the ones that apply to a prompt,
orders them by what they consume and produce, and runs each as a **separate process** with a timeout. An evaluator
talks to the runner only through JSON: one object on stdin, one object on stdout.

## Manifest — `evaluator.yaml`

| Key | Required | Type | Meaning |
|---|---|---|---|
| `name` | yes | string | Unique name; also the key of its result in the report JSON. |
| `needs_llm` | yes | bool | Must be `true` under `with-llm/` and `false` under `without-llm/`; the runner refuses a mismatch. `lpeval run --no-llm` never starts an evaluator with `needs_llm: true`. |
| `applies_to` | yes | string or list | Prompt kinds this evaluator handles: `lemmatizer`, `ontology`, `rules`, `usecases`, or `"*"` (every prompt). Kinds come from `without-llm/classify`. |
| `command` | yes | list | Program and arguments, run with the evaluator directory as the working directory, e.g. `[python3, run.py]`. |
| `description` | no | string | One line for `lpeval list`. |
| `consumes` | no | list | Keys this evaluator needs (see *Keys*). If one is absent the evaluator is not started and is reported `skip: missing input <key>`. |
| `produces` | no | list | Keys this evaluator puts in `outputs`. A key may have only one producer. |
| `timeout` | no | int (s) | Default 600. On expiry the runner kills the process (and its process group) and reports `error`. |
| `requires_env` | no | list | Environment variables that must be non-empty; otherwise `skip: <VAR> not set`. |
| `repeat` | no | int or `env:NAME` | Run this evaluator **and everything downstream of it** N times and keep the best chain (best-of-N). `env:LP_RUNS` reads N from the environment; default 1. |
| `select_best_by` | no | list | Metrics (from this evaluator or a downstream one) that rank the repeated chains: first a chain whose root did not `error`, then the highest value of each metric in order (a missing metric counts as −1). |

`lpeval check` reports duplicate names, keys produced twice and consume/produce cycles.

## Input — one JSON object on stdin

```json
{
  "prompt": {"path": "/abs/languages/russian/prompt.md", "name": "prompt.md", "text": "...",
             "iso": "rus", "iso_src": "prompt", "kinds": ["lemmatizer"], "stage": null,
             "detected_kind": "lemmatizer", "reason": "..."},
  "inputs": {"artifact.lemmatizer": "/abs/work/prompt-md/generate-lemmatizer/lemmatizer.py"},
  "workdir": "/abs/work/prompt-md/lemma-accuracy",
  "config": {"no_llm": false, "run": 1, "runs": 5}
}
```

- `prompt` — the prompt file and what `classify` found (`classify` itself receives only `path`, `name`, `text`).
- `inputs` — exactly the `consumes` keys, each with the value its producer returned (a file path, number, string,
  list or object).
- `workdir` — a fresh, empty directory for this evaluator (and this run of a repeated chain). Write files here.
- `config` — runner options; `run`/`runs` tell a repeated evaluator which repetition this is.

## Output — one JSON object on stdout

```json
{"status": "ok", "summary": "79% on 1500 UD gold tokens",
 "outputs": {"quality": {"accuracy": 0.79, "n": 1500}},
 "metrics": {"lemma_accuracy": 0.79},
 "findings": [{"severity": "warning", "text": "missing: module Syntax"}]}
```

| Field | Meaning |
|---|---|
| `status` | `ok` — passed its check; `fail` — ran and the result does not pass; `skip` — not applicable or cannot run here (say why in `summary`); `error` — the evaluator itself broke. |
| `outputs` | Values for the `produces` keys. A string that names a file **relative to `workdir`** is turned into an absolute path. |
| `metrics` | Numbers (for `select_best_by` and the report JSON). |
| `findings` | Items for a human: `severity` `error` / `warning` / `info`, `text`. |
| `summary` | One line. |

The runner reports `error` when the process exits non-zero, when stdout is not exactly one JSON object (print logs
to **stderr**, which the runner keeps as the evaluator's log), or when `status` is not one of the four values.

## Keys used by the bundled evaluators

| Key | Producer | Value |
|---|---|---|
| `prompt.kinds`, `prompt.iso`, `prompt.iso_src`, `prompt.stage`, `prompt.detected_kind`, `prompt.reason` | `classify` | Merged into `prompt` for every later evaluator. A `stage` prompt, or one with no kinds, gets no further evaluators. |
| `artifact.lemmatizer` | `generate-lemmatizer`, or the user: `--artifact lemmatizer=FILE` | Python file with a `Lemmatizer` class or a `lemmatize` function. |
| `artifact.code_blocks` | `generate-lemmatizer` (or derived from a user artifact) | JSON file: list of the fenced code blocks of the model output. |
| `artifact.output` | `generate-lemmatizer` | The raw model output (text file). |
| `artifact.ontology`, `artifact.rules`, `artifact.usecases` | `generate-artifact`, or `--artifact KIND=FILE` | The produced ontology JSON / Clingo rules / use-case text (a file; fenced blocks are extracted). |
| `quality`, `gold` | `lemma-accuracy` | Scoring details; the gold `form→lemma` cases used (JSON file). |
| `clingo` | `clingo-validate` | `{lp_blocks, clingo_parsed, clingo_failed}`. |
| `compare_ontology`, `compare_usecases`, `compare_rules` | `ontology-compare`, `usecases-compare`, `rules-compare` | `{kind, target, ok, missing, wrong, note}`; metric `conformance_ok` 1/0. |
| `lingua_rules`, `signals`, `unilemma`, `test` | `lingua-rules-tests`, `rubric`, `unilemma-baseline`, `llm-tests` | As in the harness report. |

## Writing an evaluator

Python evaluators can use `lib/lpeval_common/contract.py`:

```python
from lpeval_common.contract import read_input, emit

req = read_input()                      # the stdin object
path = req["inputs"]["artifact.rules"]
text = open(path, encoding="utf-8").read()
if "#show" not in text:
    emit("fail", findings=[{"severity": "warning", "text": "no #show directive"}], summary="no #show")
else:
    emit("ok", metrics={"show_directives": text.count("#show")}, summary="has #show")
```

The runner puts `lib/` on `PYTHONPATH` for every evaluator. Any language works: the contract is only stdin/stdout JSON.
