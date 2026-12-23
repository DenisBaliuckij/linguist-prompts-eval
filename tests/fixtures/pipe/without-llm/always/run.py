import json, sys
req = json.load(sys.stdin)
print(json.dumps({"status": "ok", "summary": ",".join(req["prompt"]["kinds"])}))
