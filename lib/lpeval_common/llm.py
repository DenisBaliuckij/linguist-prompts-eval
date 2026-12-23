"""Calls to the OpenAI-compatible LLM endpoint (moved from linguist-prompts scripts/eval_prompt.py).

Environment (read at call time): LLM_URL (default http://127.0.0.1:11434/v1/chat/completions),
LLM_MODEL (default qwen3.8:27b-mtp-128k), LLM_MAX_TOKENS (default 16000), LLM_REASONING_EFFORT
(default "low"; empty = omit the field, for a non-reasoning model).
"""
from __future__ import annotations

import ast
import json
import os
import re
import urllib.request


class LLMError(RuntimeError):
    """The model endpoint could not be reached or returned an unusable answer."""


def _cfg():
    return {"url": os.environ.get("LLM_URL", "http://127.0.0.1:11434/v1/chat/completions"),
            "model": os.environ.get("LLM_MODEL", "qwen3.8:27b-mtp-128k"),
            "max_tokens": int(os.environ.get("LLM_MAX_TOKENS", "16000") or 16000),
            "effort": os.environ.get("LLM_REASONING_EFFORT", "low")}


def _reasoning_opts(cfg):
    return {"reasoning_effort": cfg["effort"]} if cfg["effort"] else {}


def salvage_python(content: str) -> str:
    """Turn a prefill-mode reply into a runnable Python file: drop an echoed opening
    fence, cut at the closing fence, then trim any trailing truncated line until the
    remainder parses. Returns '' if nothing parseable is left."""
    c = content or ""
    if c.lstrip().startswith("```"):          # strip an echoed ```python opening line
        nl = c.find("\n"); c = c[nl + 1:] if nl >= 0 else ""
    c = c.split("\n```")[0]                    # cut at any closing fence
    lines = c.split("\n")
    while lines:
        try:
            ast.parse("\n".join(lines)); break
        except SyntaxError:
            lines.pop()
    return "\n".join(lines).strip()


def autonomous_preamble(iso: str) -> str:
    return (
        "## AUTONOMOUS EVALUATION WRAPPER (added by the grader — follow it over any conflicting instruction)\n"
        f"Target language ISO 639-3: {iso}.\n"
        "Deliver exactly ONE self-contained Python file and nothing else:\n"
        "- Define `class Lemmatizer` with `__init__(self, dev_path=\"development.tsv\")` and "
        "`lemmatize(self, form, upos, features=\"_\") -> dict` returning keys lemma, rule, confidence, reason.\n"
        "- Perform EVERY stage the prompt describes (ontology, paradigm tables, development set, rule "
        "generation) YOURSELF, internally, and INLINE whatever data the final lemmatizer needs. Do NOT "
        "reference external files except the optional dev_path, and never return a stub that leaves words unchanged.\n"
        "- You MAY use your knowledge and public resources (Universal Dependencies, UniMorph, Wiktionary, "
        "reference grammars) to build the lexicon/paradigms; inline them in the file.\n"
        "- Write `class Lemmatizer` and its `lemmatize` method FIRST, before any large data; keep any "
        "inlined lexicon COMPACT (favour general morphological rules over exhaustive tables) so the file "
        "stays complete within the reply; wrap any reading of dev_path in try/except so a missing file is harmless.\n"
        "- Standard library only; never crash; on failure return the form unchanged with confidence \"ambiguous\".\n"
        "You may follow the lab's universal-lemmatizer approach: detect the language, invert the "
        "lingua-rules paradigms for it, and fall back to adapting a related language's rules.\n\n"
        "--- ORIGINAL PROMPT ---\n")


# The assistant reply is prefilled with this skeleton so a reasoning model starts INSIDE
# the class with a WORKING __init__ (loads a form->lemma lexicon from dev_path) and the
# lemmatize() signature already open -- it then writes only the rule logic.
CODE_PREFILL = (
    "```python\n"
    "import re\n"
    "import unicodedata\n"
    "\n\n"
    "class Lemmatizer:\n"
    "    def __init__(self, dev_path=\"development.tsv\"):\n"
    "        self.lex = {}\n"
    "        try:\n"
    "            with open(dev_path, encoding=\"utf-8\") as _f:\n"
    "                for _line in _f:\n"
    "                    _p = _line.rstrip(\"\\n\").split(\"\\t\")\n"
    "                    if len(_p) >= 2:\n"
    "                        self.lex[(_p[0].lower(), _p[2] if len(_p) > 2 else \"_\")] = _p[1]\n"
    "        except Exception:\n"
    "            pass\n"
    "\n"
    "    def lemmatize(self, form, upos, features=\"_\"):\n"
)

SYSTEM_GEN = ("You are a computational-linguistics engineer. "
              "Follow the user's prompt exactly and output the lemmatizer it asks for, including the "
              "Clingo rule files (.lp) and any TSV datasets, each in its own fenced code block. "
              "If the lemmatizer needs data that is NOT attached -- a dictionary, paradigm tables, a "
              "development set, or an ontology -- do not stop and do not return an empty stub that "
              "leaves words unchanged. Obtain the data from publicly available resources for the target "
              "language (the Universal Dependencies treebank, UniMorph, Wiktionary, a reference grammar), "
              "bundle the needed lexicon/paradigms into the code, and name the sources you used.")

TEST_SYS = ("You are a computational-linguistics test engineer. You are given a rule-based "
            "lemmatizer written in Clingo (ASP). Produce test cases for it and, for EACH case, a "
            "single self-contained Clingo program that runs the lemmatizer on one surface form and "
            "exposes the result as `lemma(\"<result>\")` via `#show lemma/1.`. "
            "Reply with ONLY a JSON object: {\"cases\": [{\"form\": str, \"lemma\": str, \"program\": str}]}. "
            "`program` must contain the lemmatizer code, the input fact(s) for `form`, and end with "
            "`#show lemma/1.` so that solving prints exactly the lemma(s). Keep 6-10 diverse cases.")


def _post(cfg, body_obj, timeout):
    req = urllib.request.Request(cfg["url"], data=json.dumps(body_obj).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.load(r)
        return d["choices"][0]["message"]
    except Exception as e:  # noqa: BLE001 -- transport, HTTP status, bad JSON, missing keys
        raise LLMError(f"{type(e).__name__}: {e}"[:300]) from e


def call_llm(prompt_text: str, timeout: int = 600, code_prefill: bool = False) -> str:
    cfg = _cfg()
    messages = [{"role": "system", "content": SYSTEM_GEN}, {"role": "user", "content": prompt_text}]
    body_obj = {"model": cfg["model"], "messages": messages, "max_tokens": cfg["max_tokens"],
                "temperature": 0.2, "stream": False, **_reasoning_opts(cfg)}
    if code_prefill:
        # A reasoning model otherwise spends the ENTIRE budget "thinking" and returns empty content:
        # prefill the answer with the class skeleton, low frequency penalty, stop at the closing fence,
        # then salvage-trim to a parseable file.
        messages.append({"role": "assistant", "content": CODE_PREFILL})
        body_obj.pop("reasoning_effort", None)
        body_obj.update(temperature=0, frequency_penalty=0.1, presence_penalty=0.0, stop=["\n```"])
    msg = _post(cfg, body_obj, timeout)
    if code_prefill:
        content = msg.get("content") or ""
        code = salvage_python(content)
        if "class Lemmatizer" not in code:  # server did not echo the prefilled skeleton
            code = salvage_python(CODE_PREFILL[len("```python\n"):] + content)
        if code and "class Lemmatizer" in code:
            return f"```python\n{code}\n```"
        return call_llm(prompt_text, timeout=timeout, code_prefill=False)  # fallback: plain call
    return msg.get("content") or msg.get("reasoning_content") or ""


def llm_json(system: str, user: str, timeout: int = 600) -> dict:
    cfg = _cfg()
    body = {"model": cfg["model"], "messages": [{"role": "system", "content": system},
                                                {"role": "user", "content": user}],
            "max_tokens": cfg["max_tokens"], "temperature": 0.1, "stream": False, **_reasoning_opts(cfg)}
    msg = _post(cfg, body, timeout)
    text = msg.get("content") or msg.get("reasoning_content") or ""
    m = re.search(r"\{.*\}", text, re.DOTALL)
    return json.loads(m.group(0)) if m else {}
