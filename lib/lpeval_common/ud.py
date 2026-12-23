"""Language inference and Universal Dependencies gold staging (moved from eval_prompt.py).

Environment (read at call time): LP_AUTO (autonomous mode: infer the language from the
languages/<lang>/ folder, download UD treebanks), LP_GENERAL_DEMO (default "rus"),
LP_UD_GOLD (directory holding <iso>.conllu gold and dev_<iso>/development.tsv lexicons).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess

from . import quality

NAME2ISO = {"english": "eng", "russian": "rus", "hungarian": "hun", "armenian": "hye",
            "arabic": "ara", "tajik": "tgk", "georgian": "kat", "tongan": "ton",
            "latin": "lat", "persian": "fas", "farsi": "fas", "spanish": "spa",
            "turkish": "tur", "finnish": "fin", "german": "deu", "french": "fra"}
UD_MAP = {"eng": "UD_English-EWT", "rus": "UD_Russian-GSD", "hun": "UD_Hungarian-Szeged",
          "hye": "UD_Armenian-ArmTDP", "ara": "UD_Arabic-PADT", "lat": "UD_Latin-PROIEL",
          "fas": "UD_Persian-Seraji", "spa": "UD_Spanish-AnCora", "fin": "UD_Finnish-TDT",
          "tur": "UD_Turkish-IMST", "deu": "UD_German-GSD", "fra": "UD_French-GSD"}
ISO_HINT = re.compile(r"ISO\s*639-3[:\s]*([a-z]{3})", re.IGNORECASE)


def lp_auto() -> bool:
    return os.environ.get("LP_AUTO", "") not in ("", "0", "false", "False")


def general_demo_iso() -> str:
    return os.environ.get("LP_GENERAL_DEMO", "rus")


def iso_from_path(path: str):
    m = re.search(r"languages/([^/]+)/", path.replace("\\", "/"), re.I)
    if not m:
        return None
    name = m.group(1).lower()
    return general_demo_iso() if name == "general" else NAME2ISO.get(name)


def ensure_ud(iso: str):
    """Stage INDEPENDENT UD gold (test split) and a DEV LEXICON (train split, disjoint from
    the gold) for `iso`, downloading the treebank when LP_AUTO is set. Returns
    (gold_conllu_path, dev_dir_with_development_tsv); '' for whichever is unavailable."""
    ud_dir = os.environ.get("LP_UD_GOLD", "")
    gold = os.path.join(ud_dir, iso + ".conllu") if (ud_dir and iso) else ""
    dev_dir = os.path.join(ud_dir, "dev_" + iso) if (ud_dir and iso) else ""
    dev_tsv = os.path.join(dev_dir, "development.tsv") if dev_dir else ""
    if not (lp_auto() and ud_dir and iso and iso in UD_MAP):
        return (gold if gold and os.path.exists(gold) else ""),\
               (dev_dir if dev_tsv and os.path.exists(dev_tsv) else "")
    os.makedirs(ud_dir, exist_ok=True)
    if os.path.exists(gold) and os.path.exists(dev_tsv):
        return gold, dev_dir
    tmp = os.path.join(ud_dir, "_src_" + iso)
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        subprocess.run(["git", "clone", "--depth", "1", "-q",
                        f"https://github.com/UniversalDependencies/{UD_MAP[iso]}", tmp],
                       check=True, timeout=300)
        files = os.listdir(tmp)

        def pick(*sufs):
            for suf in sufs:
                hit = [f for f in files if f.endswith(suf)]
                if hit:
                    return os.path.join(tmp, hit[0])
            return ""
        test = pick("-ud-test.conllu", "-ud-dev.conllu")
        train = pick("-ud-train.conllu", "-ud-dev.conllu") or test
        if test and not os.path.exists(gold):
            shutil.copy(test, gold)
        if train and not os.path.exists(dev_tsv):
            try:
                pairs = quality.build_gold_from_ud(train, cap=200000, keep_identity=True, dedup=True)
                if pairs:
                    os.makedirs(dev_dir, exist_ok=True)
                    with open(dev_tsv, "w", encoding="utf-8") as f:
                        f.write("form\tlemma\tupos\tfeatures\n")
                        for c in pairs:
                            f.write(f"{c['form']}\t{c['lemma']}\t{c.get('upos','_')}\t{c.get('features','_')}\n")
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001
        pass
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return (gold if gold and os.path.exists(gold) else ""),\
           (dev_dir if dev_tsv and os.path.exists(dev_tsv) else "")
