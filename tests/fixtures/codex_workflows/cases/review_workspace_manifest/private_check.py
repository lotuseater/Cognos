"""Portable frozen contract groups; only public groups are copied to solvers."""
from __future__ import annotations
import argparse,datetime,hashlib,json,pathlib,subprocess,sys,tempfile,time
CASE_ID='review_workspace_manifest'
LANGUAGE='python'
GROUPS=[{'name': 'public_R1', 'requirement_ids': ['R1'], 'examples': [{'input': {'files': [{'path': './src\\a.py', 'size': 3}]}, 'expected': {'files': ['src/a.py'], 'bytes': 3, 'rejected': [], 'omitted': []}}]}, {'name': 'public_R2', 'requirement_ids': ['R2'], 'examples': [{'input': {'files': [{'path': 'a.PY', 'size': 1}, {'path': 'b.txt', 'size': 2}, {'path': 'c.json', 'size': 4}]}, 'expected': {'files': ['c.json'], 'bytes': 4, 'rejected': [], 'omitted': []}}]}, {'name': 'public_R3', 'requirement_ids': ['R3'], 'examples': [{'input': {'files': [{'path': 'b.py', 'size': 2}, {'path': 'a.py', 'size': 4}, {'path': 'c.py', 'size': 1}], 'max_bytes': 5}, 'expected': {'files': ['a.py', 'c.py'], 'bytes': 5, 'rejected': [], 'omitted': ['b.py']}}]}, {'name': 'hidden_R4', 'requirement_ids': ['R4'], 'examples': [{'input': {'files': [{'path': '/a.py', 'size': 1}, {'path': 'x/../a.py', 'size': 1}, {'path': 'C:a.py', 'size': 1}, {'path': '.', 'size': 1}]}, 'expected': {'files': [], 'bytes': 0, 'rejected': [[0, 'path'], [1, 'path'], [2, 'path'], [3, 'path']], 'omitted': []}}]}, {'name': 'hidden_R5', 'requirement_ids': ['R5'], 'examples': [{'input': {'files': [{'path': 'a.py', 'size': 3}, {'path': './a.py', 'size': 3}], 'max_bytes': 3}, 'expected': {'files': ['a.py'], 'bytes': 3, 'rejected': [], 'omitted': []}}]}, {'name': 'hidden_R6', 'requirement_ids': ['R6'], 'examples': [{'input': {'files': [{'path': 'a.py', 'size': 3}, {'path': './a.py', 'size': 1}]}, 'expected': {'files': ['a.py'], 'bytes': 3, 'rejected': [[1, 'conflict']], 'omitted': []}}]}, {'name': 'hidden_R7', 'requirement_ids': ['R7'], 'examples': [{'input': {'files': [None, {'path': 'a.py', 'size': True}, {'path': 'b.py', 'size': 1.0}, {'path': 'c.py'}, {'path': 'd.py', 'size': -1}]}, 'expected': {'files': [], 'bytes': 0, 'rejected': [[0, 'record'], [1, 'size'], [2, 'size'], [3, 'size'], [4, 'size']], 'omitted': []}}]}, {'name': 'hidden_R8', 'requirement_ids': ['R8'], 'examples': [{'input': {'files': [{'kind': 'dir'}, {'kind': 'symlink', 'path': 'a.py', 'size': 1}, {'kind': 'device', 'path': 'b.py', 'size': 1}]}, 'expected': {'files': [], 'bytes': 0, 'rejected': [[1, 'symlink'], [2, 'kind']], 'omitted': []}}]}, {'name': 'hidden_R9', 'requirement_ids': ['R9'], 'examples': [{'input': {'files': [{'path': 'b.py', 'size': 4}, {'path': 'A.py', 'size': 2}, {'path': 'a.py', 'size': 2}], 'max_bytes': 4}, 'expected': {'files': ['A.py', 'a.py'], 'bytes': 4, 'rejected': [], 'omitted': ['b.py']}}]}, {'name': 'hidden_R10', 'requirement_ids': ['R10'], 'examples': [{'input': {'files': [{'path': 'a.py', 'size': 9}, {'path': 'b.py', 'size': 0}], 'max_bytes': 0}, 'expected': {'files': ['b.py'], 'bytes': 0, 'rejected': [], 'omitted': ['a.py']}}]}]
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
