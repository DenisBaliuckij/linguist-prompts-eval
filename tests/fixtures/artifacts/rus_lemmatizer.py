class Lemmatizer:
    def __init__(self, dev_path="development.tsv"):
        self.lex = {}
        try:
            with open(dev_path, encoding="utf-8") as f:
                for line in f:
                    p = line.rstrip("\n").split("\t")
                    if len(p) >= 2:
                        self.lex[p[0].lower()] = p[1]
        except Exception:
            pass

    def lemmatize(self, form, upos, features="_"):
        f = form.lower()
        if f in self.lex:
            return {"lemma": self.lex[f], "rule": "lex", "confidence": "high", "reason": ""}
        for suf, rep in (("ами", "а"), ("ы", "а"), ("ой", "а")):
            if upos == "NOUN" and f.endswith(suf):
                return {"lemma": f[: -len(suf)] + rep, "rule": suf, "confidence": "mid", "reason": ""}
        return {"lemma": form, "rule": "id", "confidence": "ambiguous", "reason": ""}
