import json, os, sys
req = json.load(sys.stdin)
open(os.path.join(req["workdir"], "out.txt"), "w").write(req["prompt"]["name"] + ":" + str(req["inputs"].get("k")))
print("a log line", file=sys.stderr)
print(json.dumps({"status": "ok", "outputs": {"file": "out.txt", "n": 3}, "metrics": {"m": 0.5},
                  "findings": [{"severity": "info", "text": "hi"}], "summary": "fine"}))
