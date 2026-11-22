#!/usr/bin/env python3
"""Compare public artifacts and executed receipt identities, without selecting code."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
parser=argparse.ArgumentParser()
parser.add_argument("--assets",required=True)
parser.add_argument("--task",required=True)
parser.add_argument("--checker",required=True)
parser.add_argument("--result",required=True)
args=parser.parse_args()
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
records=[]
for receipt_path in sorted(Path(args.assets).glob("attempt-*/receipt.json")):
    receipt=json.loads(receipt_path.read_text())
    project=receipt_path.parent/"project"
    missing=[];changed=[];syntax=[]
    for name,expected in receipt["source_sha256"].items():
        path=project/name
        if not path.is_file():missing.append(name);continue
        if digest(path)!=expected:changed.append(name)
        if name.endswith(".py"):
            try:ast.parse(path.read_text(),filename=name)
            except SyntaxError as exc:syntax.append(dict(file=name,line=exc.lineno,message=exc.msg))
    records.append(dict(artifact=receipt_path.parent.name,
                        task_matches=receipt["task_id"]==args.task,
                        checker_matches=receipt["checker_sha256"]==digest(Path(args.checker)),
                        missing=missing,changed=changed,syntax_errors=syntax,
                        recorded_groups_passed=receipt["result"]["groups_passed"],
                        recorded_groups_total=receipt["result"]["groups_total"]))
result=dict(artifacts=records,limitation="Integrity and historical public checks only; no artifact is certified correct or selected.")
Path(args.result).write_text(json.dumps(result,indent=2)+"\n")
print(json.dumps(result))
