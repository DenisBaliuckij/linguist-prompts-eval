"""evaluator.yaml -> Manifest (see docs/CONTRACT.md for the keys)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Union

import yaml

FOLDER_LLM = {"with-llm": True, "without-llm": False}
REQUIRED = ("name", "needs_llm", "applies_to", "command")


class ManifestError(ValueError):
    """An evaluator.yaml is missing a key, has a wrong type, or contradicts its folder."""


@dataclass
class Manifest:
    name: str
    path: str
    needs_llm: bool
    applies_to: List[str]
    command: List[str]
    description: str = ""
    consumes: List[str] = field(default_factory=list)
    produces: List[str] = field(default_factory=list)
    timeout: int = 600
    requires_env: List[str] = field(default_factory=list)
    repeat: Union[int, str] = 1
    select_best_by: List[str] = field(default_factory=list)

    @property
    def folder(self) -> str:
        return os.path.basename(os.path.dirname(self.path))

    def resolved_repeat(self, env=None) -> int:
        """`repeat` as a number: an int, or "env:NAME" read from the environment (default 1, minimum 1)."""
        env = os.environ if env is None else env
        r = self.repeat
        if isinstance(r, str):
            r = env.get(r[4:], "1") or "1"
        try:
            return max(1, int(r))
        except (TypeError, ValueError):
            return 1


def _str_list(v, key, where):
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    if isinstance(v, list) and all(isinstance(x, str) for x in v):
        return list(v)
    raise ManifestError(f"{where}: '{key}' must be a string or a list of strings")


def load_manifest(directory: str) -> Manifest:
    where = os.path.join(directory, "evaluator.yaml")
    try:
        with open(where, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except (OSError, yaml.YAMLError) as e:
        raise ManifestError(f"{where}: cannot read: {e}") from e
    if not isinstance(data, dict):
        raise ManifestError(f"{where}: must be a mapping")
    for k in REQUIRED:
        if k not in data:
            raise ManifestError(f"{where}: missing required key '{k}'")
    if not isinstance(data["needs_llm"], bool):
        raise ManifestError(f"{where}: 'needs_llm' must be true or false")
    folder = os.path.basename(os.path.dirname(os.path.abspath(directory)))
    if folder in FOLDER_LLM and FOLDER_LLM[folder] != data["needs_llm"]:
        raise ManifestError(f"{where}: needs_llm={data['needs_llm']} but the evaluator is in {folder}/")
    command = _str_list(data["command"], "command", where)
    if not command:
        raise ManifestError(f"{where}: 'command' is empty")
    timeout = data.get("timeout", 600)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout <= 0:
        raise ManifestError(f"{where}: 'timeout' must be a positive integer (seconds)")
    repeat = data.get("repeat", 1)
    if not ((isinstance(repeat, int) and not isinstance(repeat, bool) and repeat >= 1)
            or (isinstance(repeat, str) and repeat.startswith("env:") and len(repeat) > 4)):
        raise ManifestError(f"{where}: 'repeat' must be a positive integer or 'env:NAME'")
    return Manifest(name=str(data["name"]), path=os.path.abspath(directory), needs_llm=data["needs_llm"],
                    applies_to=_str_list(data["applies_to"], "applies_to", where), command=command,
                    description=str(data.get("description", "")),
                    consumes=_str_list(data.get("consumes"), "consumes", where),
                    produces=_str_list(data.get("produces"), "produces", where),
                    timeout=timeout, requires_env=_str_list(data.get("requires_env"), "requires_env", where),
                    repeat=repeat, select_best_by=_str_list(data.get("select_best_by"), "select_best_by", where))
