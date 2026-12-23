# linguist-prompts-eval

Оценка промптов из [linguist-prompts](https://github.com/DenisBaliuckij/linguist-prompts): раннер `lpeval` находит
**скрипты-оценщики** и запускает те, что подходят к промпту. Каждый оценщик — отдельная папка с манифестом
`evaluator.yaml` и скриптом; он работает в отдельном процессе с ограничением по времени и общается с раннером через
JSON ([docs/CONTRACT.md](docs/CONTRACT.md)).

*English below.*

## Две папки

| Папка | Что внутри | Нужна модель? |
|---|---|---|
| [`with-llm/`](with-llm) | `generate-lemmatizer` — промпт → модель → лемматизатор (лучший из `LP_RUNS` запусков); `generate-artifact` — онтология / правила / сценарии использования; `llm-tests` — модель пишет тестовые случаи и Clingo-драйверы | да |
| [`without-llm/`](without-llm) | `classify` — тип промпта и язык; `lemma-accuracy` — доля правильных лемм на эталоне UD (с базовой линией «без изменений», «только словарь», «только правила»); `clingo-validate`; `lingua-rules-tests`; `ontology-compare`, `usecases-compare`, `rules-compare` — чего не хватает или что неверно относительно эталона; `unilemma-baseline`; `rubric` | нет |

Оценщики без модели работают и сами по себе: лингвист может проверить лемматизатор, онтологию или правила,
написанные вручную, без GPU.

## Быстрый старт

```bash
git clone https://github.com/DenisBaliuckij/linguist-prompts-eval && cd linguist-prompts-eval
pip install PyYAML "clingo>=5.6"          # clingo необязателен
export PYTHONPATH=lib:.

# 1) полная оценка промпта моделью (любая OpenAI-совместимая точка доступа)
LLM_URL=http://127.0.0.1:11434/v1/chat/completions LP_RUNS=5 LP_AUTO=1 LP_UD_GOLD=./ud-gold \
  python -m lpeval run ../linguist-prompts/languages/russian/prompt.md --out report.md --json report.json

# 2) без модели: оценить готовый лемматизатор
LP_UD_GOLD=./ud-gold python -m lpeval run --no-llm --artifact lemmatizer=my_lemmatizer.py prompt.md

python -m lpeval list     # все оценщики
python -m lpeval check    # проверка манифестов
```

Отчёт — тот же, что публикуется в merge request'ах linguist-prompts: таблица успешности лемматизаторов,
список расхождений онтологий/правил с эталоном и таблица «как классифицирован каждый промпт». Код выхода 1,
если хотя бы один промпт не прошёл.

> **Безопасность.** `lemma-accuracy` и `llm-tests` выполняют код, написанный моделью (или присланный вами): в отдельном процессе с таймаутом, но с правами вашего пользователя. Оценивайте чужие и сгенерированные артефакты в контейнере или изолированной среде.

## Настройки (переменные окружения)

| Переменная | Значение |
|---|---|
| `LLM_URL`, `LLM_MODEL` | Точка доступа и модель (по умолчанию `http://127.0.0.1:11434/v1/chat/completions`, `qwen3.8:27b-mtp-128k`) |
| `LLM_MAX_TOKENS`, `LLM_REASONING_EFFORT` | Бюджет ответа (16000) и ограничение рассуждений (`low`; пусто — не передавать) |
| `LP_RUNS` | Сколько раз генерировать и оценивать каждый промпт; в отчёт идёт лучший запуск (по умолчанию 1) |
| `LP_AUTO` | Автономный режим: язык из папки `languages/<язык>/`, загрузка трибанка UD, обёртка промпта |
| `LP_UD_GOLD` | Папка с эталоном `<iso>.conllu` и словарём `dev_<iso>/development.tsv` |
| `LINGUA_RULES` | Копия [lingua-rules](https://github.com/DenisBaliuckij/lingua-rules) (тесты и эталон правил) |
| `LP_PROMPTS_REPO`, `LP_ONTO_REFS` | Где искать эталонные онтологии (`languages/*/*.json` и дополнительные папки) |
| `UNILEMMA_URL` | Универсальный лемматизатор для сравнения (необязательно) |
| `PROMPT_EVAL_MIN_ACCURACY` | Жёсткий порог (0..1); иначе порог = базовая линия + 5 п.п. |

## Как добавить оценщик

Создайте папку в `with-llm/` или `without-llm/` с `evaluator.yaml` и скриптом на любом языке:

```yaml
name: has-show
description: The produced rules expose results with #show
needs_llm: false
applies_to: [rules]
consumes: [artifact.rules]
command: [python3, run.py]
timeout: 60
```

Скрипт читает JSON со stdin и печатает один JSON в stdout — пример и все ключи в [docs/CONTRACT.md](docs/CONTRACT.md).
Раннер подхватит его сам; `python -m lpeval check` проверит манифест.

---

## English

`lpeval` evaluates [linguist-prompts](https://github.com/DenisBaliuckij/linguist-prompts) prompts by running
**evaluator scripts**: each is a folder with an `evaluator.yaml` manifest and a script, run as its own process with a
timeout, talking JSON over stdin/stdout ([docs/CONTRACT.md](docs/CONTRACT.md)).

- [`with-llm/`](with-llm) — evaluators that call the model: `generate-lemmatizer` (best of `LP_RUNS`),
  `generate-artifact` (ontology / rules / use cases), `llm-tests` (model-written Clingo driver tests).
- [`without-llm/`](without-llm) — deterministic evaluators: `classify` (prompt type and language),
  `lemma-accuracy` (token-level success rate on UD gold, with identity baseline, dictionary-only floor and
  rules-only score), `clingo-validate`, `lingua-rules-tests`, `ontology-compare` / `usecases-compare` /
  `rules-compare` (only what is missing or wrong vs the reference), `unilemma-baseline`, `rubric`.

Run `python -m lpeval run PROMPT…` for the full evaluation, or `python -m lpeval run --no-llm --artifact
lemmatizer=FILE PROMPT` to score a hand-written artifact with no model. The report is the one linguist-prompts posts on
merge requests; the exit code is 1 when any prompt does not pass. Configuration is by environment variables (table
above). To add an evaluator, drop a folder with a manifest and a script into either directory — see the example above
and [docs/CONTRACT.md](docs/CONTRACT.md).

**Security:** `lemma-accuracy` and `llm-tests` execute model-written (or user-supplied) code — in a separate process with a timeout, but with your user's permissions. Evaluate untrusted or generated artifacts inside a container or another sandbox.

`tools/parity_check.py` compares this runner with the original harness scripts on the same artifacts.

License: [CC BY 4.0](LICENSE), as linguist-prompts.
