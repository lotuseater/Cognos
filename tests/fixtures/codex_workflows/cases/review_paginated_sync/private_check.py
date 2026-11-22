"""Portable frozen contract groups; only public groups are copied to solvers."""
from __future__ import annotations
import argparse,datetime,hashlib,json,pathlib,subprocess,sys,tempfile,time
CASE_ID='review_paginated_sync'
LANGUAGE='python'
GROUPS=[{'name': 'public_R1', 'requirement_ids': ['R1'], 'examples': [{'input': {'pages': [{'cursor': 'b', 'next': None, 'items': [{'id': 'z', 'version': 1, 'value': 'x'}]}, {'cursor': None, 'next': 'b', 'items': [{'id': 'a', 'version': 1, 'value': 'x'}]}]}, 'expected': {'rows': [{'id': 'a', 'version': 1, 'value': 'x'}, {'id': 'z', 'version': 1, 'value': 'x'}], 'visited': [None, 'b'], 'error': None}}]}, {'name': 'public_R2', 'requirement_ids': ['R2'], 'examples': [{'input': {'pages': [{'cursor': None, 'next': 'b', 'items': [{'id': 'a', 'version': 1, 'value': 'old'}]}, {'cursor': 'b', 'next': None, 'items': [{'id': 'a', 'version': 2, 'value': 'new'}]}]}, 'expected': {'rows': [{'id': 'a', 'version': 2, 'value': 'new'}], 'visited': [None, 'b'], 'error': None}}]}, {'name': 'public_R3', 'requirement_ids': ['R3'], 'examples': [{'input': {'pages': [{'cursor': None, 'next': 'b', 'items': [{'id': 'a', 'version': 2, 'value': 'x'}]}, {'cursor': 'b', 'next': 'c', 'items': [{'id': 'a', 'version': 3, 'deleted': True}]}, {'cursor': 'c', 'next': None, 'items': [{'id': 'a', 'version': 1, 'value': 'old'}]}]}, 'expected': {'rows': [], 'visited': [None, 'b', 'c'], 'error': None}}]}, {'name': 'hidden_R4', 'requirement_ids': ['R4'], 'examples': [{'input': {'pages': [{'cursor': None, 'next': 'b', 'items': [{'id': 'a', 'version': 3, 'value': 'kept'}]}, {'cursor': 'b', 'next': None, 'items': [{'id': 'a', 'version': 1, 'value': 'old'}, {'id': 'a', 'version': 3, 'value': 'kept'}]}]}, 'expected': {'rows': [{'id': 'a', 'version': 3, 'value': 'kept'}], 'visited': [None, 'b'], 'error': None}}]}, {'name': 'hidden_R5', 'requirement_ids': ['R5'], 'examples': [{'input': {'pages': [{'cursor': None, 'next': 'b', 'items': [{'id': 'a', 'version': 1, 'value': 'old'}]}, {'cursor': 'b', 'next': None, 'items': [{'id': 'b', 'version': 1, 'value': 'x'}, {'id': 'a', 'version': 1, 'value': 'different'}]}]}, 'expected': {'rows': [{'id': 'a', 'version': 1, 'value': 'old'}], 'visited': [None], 'error': 'conflict'}}]}, {'name': 'hidden_R6', 'requirement_ids': ['R6'], 'examples': [{'input': {'pages': [{'cursor': None, 'next': 'b', 'items': [{'id': 'a', 'version': 1, 'value': 'x'}]}, {'cursor': 'b', 'next': None, 'items': [{'id': 'b', 'version': 2, 'value': 'x'}, {'id': 'c', 'version': True, 'value': 'x'}]}]}, 'expected': {'rows': [{'id': 'a', 'version': 1, 'value': 'x'}], 'visited': [None], 'error': 'invalid_page'}}]}, {'name': 'hidden_R7', 'requirement_ids': ['R7'], 'examples': [{'input': {'pages': [{'cursor': None, 'next': 'b', 'items': [{'id': 'a', 'version': 1, 'value': 'x'}]}, {'cursor': 'b', 'next': 'b', 'items': []}]}, 'expected': {'rows': [{'id': 'a', 'version': 1, 'value': 'x'}], 'visited': [None, 'b'], 'error': 'cycle'}}]}, {'name': 'hidden_R8', 'requirement_ids': ['R8'], 'examples': [{'input': {'pages': [{'cursor': None, 'next': 'absent', 'items': []}]}, 'expected': {'rows': [], 'visited': [None], 'error': 'missing'}}]}, {'name': 'hidden_R9', 'requirement_ids': ['R9'], 'examples': [{'input': {'start': 'b', 'pages': [{'cursor': None, 'next': 'b', 'items': [{'id': 'a', 'version': 1, 'value': 'x'}]}, {'cursor': 'b', 'next': None, 'items': [{'id': 'b', 'version': 1, 'value': 'x'}]}]}, 'expected': {'rows': [{'id': 'b', 'version': 1, 'value': 'x'}], 'visited': ['b'], 'error': None}}]}, {'name': 'hidden_R10', 'requirement_ids': ['R10'], 'examples': [{'input': {'pages': [{'cursor': None, 'next': None, 'items': [{'id': 'a', 'version': 1, 'value': 'x'}]}, {'cursor': None, 'next': None, 'items': [{'id': 'b', 'version': 2, 'value': 'x'}]}]}, 'expected': {'rows': [], 'visited': [], 'error': 'duplicate_cursor'}}]}]
def source_hashes(root):
    return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and p.suffix in (".py",".cpp",".h",".hpp")
            and "__pycache__" not in p.parts and ".git" not in p.parts}
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--project",required=True)
    parser.add_argument("--result")
    args=parser.parse_args();project=pathlib.Path(args.project).resolve()
    started=time.perf_counter();build=None;groups=[];hashes=source_hashes(project)
    with tempfile.TemporaryDirectory(prefix="workflow_check_") as temp:
        if LANGUAGE=="cpp":
            binary=pathlib.Path(temp)/"app"
            command=["g++-14","-std=c++17","-O0","-I",str(project/"include")]+[str(p) for p in sorted((project/"src").glob("*.cpp"))]+["-o",str(binary)]
            proc=subprocess.run(command,text=True,capture_output=True,timeout=40)
            build={"command":command,"returncode":proc.returncode,"stdout":proc.stdout,"stderr":proc.stderr}
            invoke=[str(binary)]
        else:invoke=[sys.executable,str(project/"main.py")]
        for group in GROUPS:
            row={"name":group["name"],"requirement_ids":group["requirement_ids"],"passed":True,"detail":""}
            if build and build["returncode"]:
                row.update(passed=False,detail="Compilation failed: "+build["stderr"][-5000:])
            else:
                observations=[]
                for example in group["examples"]:
                    raw=example["input"] if LANGUAGE=="cpp" else json.dumps(example["input"])
                    try:
                        proc=subprocess.run(invoke,input=raw,text=True,capture_output=True,cwd=project,timeout=5)
                        actual=proc.stdout.splitlines() if LANGUAGE=="cpp" else json.loads(proc.stdout)
                        observation={"returncode":proc.returncode,"actual":actual,"expected":example["expected"],"stderr":proc.stderr}
                        if proc.returncode!=0 or json.dumps(actual,sort_keys=True,separators=(",",":"))!=json.dumps(example["expected"],sort_keys=True,separators=(",",":")):row["passed"]=False
                    except Exception as exc:
                        row["passed"]=False;observation={"error":type(exc).__name__+": "+str(exc)}
                    observations.append(observation)
                if not row["passed"]:row["detail"]=json.dumps(observations,ensure_ascii=False)
            groups.append(row)
    report={"case_id":CASE_ID,"source_sha256":hashes,"executed_at_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "groups_passed":sum(x["passed"] for x in groups),"groups_total":len(groups),
            "fully_passing":all(x["passed"] for x in groups),"groups":groups,
            "elapsed_seconds":time.perf_counter()-started,"build":build}
    report["source_unchanged_during_check"]=source_hashes(project)==hashes
    if args.result:pathlib.Path(args.result).write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
    return 0 if report["fully_passing"] else 1
if __name__=="__main__":raise SystemExit(main())
