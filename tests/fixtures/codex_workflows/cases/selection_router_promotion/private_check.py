"""Portable frozen contract groups; only public groups are copied to solvers."""
from __future__ import annotations
import argparse,datetime,hashlib,json,pathlib,subprocess,sys,tempfile,time
CASE_ID='selection_router_promotion'
LANGUAGE='python'
GROUPS=[{'name': 'public_R1', 'requirement_ids': ['R1'], 'examples': [{'input': {'routes': [{'path': '/users/{id}', 'handler': 'user', 'method': 'GET'}], 'requests': [{'path': '/users/42', 'method': 'GET'}]}, 'expected': {'error': None, 'responses': [{'status': 200, 'handler': 'user', 'params': {'id': '42'}}]}}]}, {'name': 'public_R2', 'requirement_ids': ['R2'], 'examples': [{'input': {'routes': [{'path': '/users/{id}', 'handler': 'generic', 'method': 'GET'}, {'path': '/users/me', 'handler': 'self', 'method': 'GET'}], 'requests': [{'path': '/users/me', 'method': 'GET'}]}, 'expected': {'error': None, 'responses': [{'status': 200, 'handler': 'self', 'params': {}}]}}]}, {'name': 'public_R3', 'requirement_ids': ['R3'], 'examples': [{'input': {'routes': [{'path': '/a', 'handler': 'get', 'method': 'GET'}], 'requests': [{'path': '/a', 'method': 'head'}]}, 'expected': {'error': None, 'responses': [{'status': 200, 'handler': 'get', 'params': {}}]}}]}, {'name': 'hidden_R4', 'requirement_ids': ['R4'], 'examples': [{'input': {'routes': [{'path': '/a', 'handler': 'a', 'method': 'GET'}], 'requests': [{'path': '/a/b', 'method': 'GET'}, {'path': '/ab', 'method': 'GET'}]}, 'expected': {'error': None, 'responses': [{'status': 404}, {'status': 404}]}}]}, {'name': 'hidden_R5', 'requirement_ids': ['R5'], 'examples': [{'input': {'routes': [{'path': '/a/{id}/', 'handler': 'a', 'method': 'GET'}], 'requests': [{'path': '//a//x/?sort=1', 'method': 'GET'}]}, 'expected': {'error': None, 'responses': [{'status': 200, 'handler': 'a', 'params': {'id': 'x'}}]}}]}, {'name': 'hidden_R6', 'requirement_ids': ['R6'], 'examples': [{'input': {'routes': [{'path': '/a/*rest', 'handler': 'wild', 'method': 'GET'}, {'path': '/a/{id}', 'handler': 'one', 'method': 'GET'}], 'requests': [{'path': '/a', 'method': 'GET'}, {'path': '/a/x', 'method': 'GET'}, {'path': '/a/x/y', 'method': 'GET'}]}, 'expected': {'error': None, 'responses': [{'status': 200, 'handler': 'wild', 'params': {'rest': ''}}, {'status': 200, 'handler': 'one', 'params': {'id': 'x'}}, {'status': 200, 'handler': 'wild', 'params': {'rest': 'x/y'}}]}}]}, {'name': 'hidden_R7', 'requirement_ids': ['R7'], 'examples': [{'input': {'routes': [{'path': '/a', 'handler': 'g', 'method': 'GET'}, {'path': '/a', 'handler': 'p', 'method': 'POST'}], 'requests': [{'path': '/a', 'method': 'DELETE'}]}, 'expected': {'error': None, 'responses': [{'status': 405, 'allow': ['GET', 'HEAD', 'POST']}]}}]}, {'name': 'hidden_R8', 'requirement_ids': ['R8'], 'examples': [{'input': {'routes': [{'path': '/{x}/{x}', 'handler': 'bad', 'method': 'GET'}], 'requests': [{'path': '/a/b', 'method': 'GET'}]}, 'expected': {'error': 'invalid_routes', 'responses': []}}]}, {'name': 'hidden_R9', 'requirement_ids': ['R9'], 'examples': [{'input': {'routes': [{'path': '/a/me', 'handler': 'get', 'method': 'GET'}, {'path': '/a/{id}', 'handler': 'post', 'method': 'POST'}], 'requests': [{'path': '/a/me', 'method': 'post'}]}, 'expected': {'error': None, 'responses': [{'status': 200, 'handler': 'post', 'params': {'id': 'me'}}]}}]}, {'name': 'hidden_R10', 'requirement_ids': ['R10'], 'examples': [{'input': {'routes': [{'path': '/a', 'handler': 'a', 'method': 'GET'}], 'requests': [{'path': '/a/../a', 'method': 'GET'}, {'path': 'a', 'method': 'GET'}, {'path': '/a', 'method': 'GET'}]}, 'expected': {'error': None, 'responses': [{'status': 400}, {'status': 400}, {'status': 200, 'handler': 'a', 'params': {}}]}}]}]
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
