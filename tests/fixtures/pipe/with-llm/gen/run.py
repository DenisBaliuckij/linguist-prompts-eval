import json, os, sys
req = json.load(sys.stdin)
c = os.environ["LPEVAL_TEST_COUNTER"]
n = int(open(c).read()) if os.path.exists(c) else 0
open(c, "w").write(str(n + 1))
vals = [0.2, 0.9, 0.5]
open(os.path.join(req["workdir"], "lem.txt"), "w").write(str(vals[n % 3]))
print(json.dumps({"status": "ok", "outputs": {"artifact.lemmatizer": "lem.txt"}}))
