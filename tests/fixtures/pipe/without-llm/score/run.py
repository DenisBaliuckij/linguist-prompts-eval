import json, sys
req = json.load(sys.stdin)
v = float(open(req["inputs"]["artifact.lemmatizer"]).read())
print(json.dumps({"status": "ok" if v > 0.5 else "fail", "outputs": {"quality": {"accuracy": v}},
                  "metrics": {"acc": v}, "summary": req["prompt"]["iso"]}))
