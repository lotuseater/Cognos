"""Portable frozen contract groups; only public groups are copied to solvers."""
from __future__ import annotations
import argparse,datetime,hashlib,json,pathlib,subprocess,sys,tempfile,time
CASE_ID='hypothesis_retry_dispatch_cpp'
LANGUAGE='cpp'
GROUPS=[{'name': 'public_R1', 'requirement_ids': ['R1'], 'examples': [{'input': 'ADD a 10 2\nTAKE 9 1\nTAKE 10 1\n', 'expected': ['ADDED', 'RUN -', 'RUN a']}]}, {'name': 'public_R2', 'requirement_ids': ['R2'], 'examples': [{'input': 'ADD a 10 2\nADD a 0 5\nGET a\n', 'expected': ['ADDED', 'DUPLICATE', 'a:pending:10:0']}]}, {'name': 'public_R3', 'requirement_ids': ['R3'], 'examples': [{'input': 'ADD z 5 2\nADD a 5 2\nADD q 2 2\nTAKE 5 3\n', 'expected': ['ADDED', 'ADDED', 'ADDED', 'RUN q,z,a']}]}, {'name': 'hidden_R4', 'requirement_ids': ['R4'], 'examples': [{'input': 'ADD x 0 2\nTAKE 0 1\nTAKE 0 1\nGET x\n', 'expected': ['ADDED', 'RUN x', 'RUN -', 'x:running:0:1']}]}, {'name': 'hidden_R5', 'requirement_ids': ['R5'], 'examples': [{'input': 'ADD x 0 1\nTAKE 0 1\nFINISH x retry 3 4\nGET x\nTAKE 7 1\n', 'expected': ['ADDED', 'RUN x', 'ACK', 'x:failed:0:1', 'RUN -']}]}, {'name': 'hidden_R6', 'requirement_ids': ['R6'], 'examples': [{'input': 'FINISH missing ok 0 0\nADD x 0 2\nFINISH x ok 0 0\nTAKE 0 1\nFINISH x ok 0 0\nGET x\nFINISH x retry 2 2\n', 'expected': ['IGNORED', 'ADDED', 'IGNORED', 'RUN x', 'ACK', 'x:complete:0:1', 'IGNORED']}]}, {'name': 'hidden_R7', 'requirement_ids': ['R7'], 'examples': [{'input': 'ADD x 0 2\nTAKE 0 0\nTAKE 0 1\nFINISH x retry 3 4\nTAKE 6 1\nGET x\nTAKE 7 1\n', 'expected': ['ADDED', 'RUN -', 'RUN x', 'ACK', 'RUN -', 'x:pending:7:1', 'RUN x']}]}, {'name': 'hidden_R8', 'requirement_ids': ['R8'], 'examples': [{'input': 'ADD x -1 2\nADD x 3oops 2\nADD x 0 0\nADD x 1000000001 2\nADD x 0 2\nTAKE 0 101\nGET x\n', 'expected': ['INVALID', 'INVALID', 'INVALID', 'INVALID', 'ADDED', 'INVALID', 'x:pending:0:0']}]}, {'name': 'hidden_R9', 'requirement_ids': ['R9'], 'examples': [{'input': 'ADD bad/id 0 2\nADD good-id 0 2 extra\nADD good_id 0 2\nTAKE 0 1\nFINISH good_id mystery 0 0\nGET good_id\nBOGUS\n', 'expected': ['INVALID', 'INVALID', 'ADDED', 'RUN good_id', 'INVALID', 'good_id:running:0:1', 'INVALID']}]}, {'name': 'hidden_R10', 'requirement_ids': ['R10'], 'examples': [{'input': 'ADD x 0 1\nADD y 0 2\nTAKE 0 1\nFINISH x retry 1 0\nADD x 0 10\nFINISH x ok 0 0\nTAKE 0 2\nGET x\n', 'expected': ['ADDED', 'ADDED', 'RUN x', 'ACK', 'DUPLICATE', 'IGNORED', 'RUN y', 'x:failed:0:1']}]}]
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
