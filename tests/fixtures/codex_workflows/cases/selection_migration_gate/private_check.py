"""Portable frozen contract groups; only public groups are copied to solvers."""
from __future__ import annotations
import argparse,datetime,hashlib,json,pathlib,subprocess,sys,tempfile,time
CASE_ID='selection_migration_gate'
LANGUAGE='python'
GROUPS=[{'name': 'public_R1', 'requirement_ids': ['R1'], 'examples': [{'input': {'records': [{'id': 'a', 'name': ' A '}]}, 'expected': {'records': [{'id': 'a', 'display_name': 'A', 'version': 2, 'enabled': True, 'tags': []}], 'error': None, 'failed_index': None}}]}, {'name': 'public_R2', 'requirement_ids': ['R2'], 'examples': [{'input': {'records': [{'id': 'a', 'name': 'A', 'enabled': 'FALSE', 'tags': [' X ', 'x', 'Y', ' ']}]}, 'expected': {'records': [{'id': 'a', 'display_name': 'A', 'version': 2, 'enabled': False, 'tags': ['x', 'y']}], 'error': None, 'failed_index': None}}]}, {'name': 'public_R3', 'requirement_ids': ['R3'], 'examples': [{'input': {'records': [{'id': 'a', 'name': 'A'}, {'id': 'b', 'name': ''}]}, 'expected': {'records': [{'id': 'a', 'name': 'A'}, {'id': 'b', 'name': ''}], 'error': 'invalid_name', 'failed_index': 1}}]}, {'name': 'hidden_R4', 'requirement_ids': ['R4'], 'examples': [{'input': {'records': [{'id': 'a', 'name': 'A', 'display_name': 'B'}]}, 'expected': {'records': [{'id': 'a', 'name': 'A', 'display_name': 'B'}], 'error': 'conflicting_name', 'failed_index': 0}}]}, {'name': 'hidden_R5', 'requirement_ids': ['R5'], 'examples': [{'input': {'records': [{'id': 'a', 'display_name': 'A', 'version': 2, 'enabled': False, 'tags': ['x']}]}, 'expected': {'records': [{'id': 'a', 'display_name': 'A', 'version': 2, 'enabled': False, 'tags': ['x']}], 'error': None, 'failed_index': None}}]}, {'name': 'hidden_R6', 'requirement_ids': ['R6'], 'examples': [{'input': {'records': [{'id': 'a', 'name': 'A'}, {'id': 'a', 'name': 'B'}]}, 'expected': {'records': [{'id': 'a', 'name': 'A'}, {'id': 'a', 'name': 'B'}], 'error': 'duplicate_id', 'failed_index': 1}}]}, {'name': 'hidden_R7', 'requirement_ids': ['R7'], 'examples': [{'input': {'records': [{'id': 'b', 'name': 'B', 'extra': {'items': [1, {'x': 2}]}}]}, 'expected': {'records': [{'id': 'b', 'display_name': 'B', 'version': 2, 'enabled': True, 'tags': [], 'extra': {'items': [1, {'x': 2}]}}], 'error': None, 'failed_index': None}}]}, {'name': 'hidden_R8', 'requirement_ids': ['R8'], 'examples': [{'input': {'records': [{'id': 'a', 'name': 'A', 'version': True}]}, 'expected': {'records': [{'id': 'a', 'name': 'A', 'version': True}], 'error': 'unsupported_version', 'failed_index': 0}}, {'input': {'records': [{'id': 'a', 'display_name': 'A', 'version': 2, 'enabled': 'true'}]}, 'expected': {'records': [{'id': 'a', 'display_name': 'A', 'version': 2, 'enabled': 'true'}], 'error': 'invalid_enabled', 'failed_index': 0}}]}, {'name': 'hidden_R9', 'requirement_ids': ['R9'], 'examples': [{'input': {'records': [{'id': 'a', 'name': 'A', 'tags': ['x', 1]}]}, 'expected': {'records': [{'id': 'a', 'name': 'A', 'tags': ['x', 1]}], 'error': 'invalid_tags', 'failed_index': 0}}]}, {'name': 'hidden_R10', 'requirement_ids': ['R10'], 'examples': [{'input': {'records': []}, 'expected': {'records': [], 'error': None, 'failed_index': None}}, {'input': {'records': [{'name': 'A'}, {'id': 'b', 'name': ''}]}, 'expected': {'records': [{'name': 'A'}, {'id': 'b', 'name': ''}], 'error': 'invalid_id', 'failed_index': 0}}]}]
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
