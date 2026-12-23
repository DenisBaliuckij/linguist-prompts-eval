import json, re, sys
req = json.load(sys.stdin)
t = req["prompt"]["text"]
kinds = re.findall(r"KIND=(\w+)", t)
stage = "evaluation" if "STAGE" in t else None
print(json.dumps({"status": "ok", "outputs": {"prompt.kinds": kinds, "prompt.iso": "rus", "prompt.stage": stage}}))
