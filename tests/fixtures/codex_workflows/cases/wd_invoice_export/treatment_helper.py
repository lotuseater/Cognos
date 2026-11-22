#!/usr/bin/env python3
"""Organize public, executed failures; never infer a fix or correctness label."""
import argparse
import json
from pathlib import Path
parser=argparse.ArgumentParser()
parser.add_argument("--log",required=True)
parser.add_argument("--result",required=True)
args=parser.parse_args()
path=Path(args.log)
seen=set();summaries=[]
for line_number,line in enumerate(path.read_text().splitlines(),1):
    if not line.startswith("CHECK_FAILURE "):
        continue
    item=json.loads(line[len("CHECK_FAILURE "):])
    identity=(item["name"],item["detail"])
    if identity in seen:
        continue
    seen.add(identity)
    if len(summaries)<3:
        summaries.append(dict(group=item["name"],message=item["detail"][:160],
                              source=f"{path.name}:L{line_number}"))
result=dict(diagnostics=summaries,raw_log=str(path),distinct_failures=len(seen),
            limitation="Public check observations only; summaries are truncated and do not certify a repair.")
Path(args.result).write_text(json.dumps(result,indent=2)+"\n")
print(json.dumps(result))
