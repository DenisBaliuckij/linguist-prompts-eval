"""Rubric signals of the prompt text (harness rubric_signals)."""
from lpeval_common import legacy
from lpeval_common.contract import emit, read_input

req = read_input()
s = legacy.rubric_signals(req["prompt"]["text"])
emit("ok", outputs={"signals": s}, metrics={"rubric_signals": float(sum(s.values()))},
     summary=f"{sum(s.values())}/4 rubric signals")
