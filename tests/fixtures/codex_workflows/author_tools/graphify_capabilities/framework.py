"""Author-only builder for the first four broader workflow families."""
from __future__ import annotations
import datetime,difflib,hashlib,json,pathlib,shutil,subprocess,sys,tempfile,textwrap
ROOT=pathlib.Path(__file__).resolve().parents[2]
CASE_ROOT=ROOT/"cases"
PY_ENTRY='''import json,sys\nfrom service import run\nif __name__ == "__main__":\n    payload=json.load(sys.stdin)\n    print(json.dumps(run(payload),sort_keys=True))\n'''
COGNOS="https://github.com/lotuseater/Cognos/blob/9d6580da975977a3c4839b29c7a638bd5c854788/src/orchestration/team_orchestrator.cpp"
FUSION="https://github.com/lotuseater/Cognos/blob/9d6580da975977a3c4839b29c7a638bd5c854788/src/orchestration/evidence_fusion.cpp"
TRACKER="https://github.com/lotuseater/Cognos/blob/aa77b3940de545e64849b6f2b07502f3831a8769/docs/research/probabilistic_tracker_transfer_2026_11.md"
CHECK_TEMPLATE=r'''"""Portable frozen contract groups; only public groups are copied to solvers."""
from __future__ import annotations
import argparse,datetime,hashlib,json,pathlib,subprocess,sys,tempfile,time
CASE_ID=__CASE_ID__
LANGUAGE=__LANGUAGE__
GROUPS=__GROUPS__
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
'''
def clean(s):return textwrap.dedent(s).lstrip("\n").rstrip()+"\n"
def example(inp,expected):return {"input":inp,"expected":expected}
def group(n,*examples):return {"name":("public_" if n<=3 else "hidden_")+f"R{n}","requirement_ids":[f"R{n}"],"examples":list(examples)}
def write_tree(root,files):
    root.mkdir(parents=True,exist_ok=True)
    for rel,text in files.items():
        p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(clean(text))
def checker(case_id,lang,groups):
    return CHECK_TEMPLATE.replace("__CASE_ID__",repr(case_id)).replace("__LANGUAGE__",repr(lang)).replace("__GROUPS__",repr(groups))
def hashes(root):
    return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}
def check(case,project,public=False):
    script=case/("public_check.py" if public else "private_check.py")
    proc=subprocess.run([sys.executable,str(script),"--project",str(project)],text=True,capture_output=True,timeout=120)
    try:result=json.loads(proc.stdout)
    except Exception:raise RuntimeError(f"{script}: {proc.stdout[-1000:]} {proc.stderr[-3000:]}")
    return result
def patch(before,after):
    sections=[]
    for rel in sorted(set(before)|set(after)):
        a=clean(before[rel]) if rel in before else "";b=clean(after[rel]) if rel in after else ""
        if a!=b:sections.extend(difflib.unified_diff(a.splitlines(keepends=True),b.splitlines(keepends=True),fromfile="a/"+rel if a else "/dev/null",tofile="b/"+rel))
    return "".join(sections)
def build_case(case_id,mechanism,title,overview,requirements,baseline,reference,groups,mutant,mutant_reason,*,language="python",candidate_files=None,provenance_stress=None,stale_replacement=None):
    assert len(requirements)==10 and len(groups)==10
    assert all(g["name"]==("public_" if i<3 else "hidden_")+f"R{i+1}" for i,g in enumerate(groups))
    case=CASE_ROOT/case_id
    if case.exists():shutil.rmtree(case)
    case.mkdir(parents=True)
    write_tree(case/"project",baseline);write_tree(case/"reference",reference)
    (case/"reference.patch").write_text(patch(baseline,reference))
    (case/"public_check.py").write_text(checker(case_id,language,groups[:3]))
    (case/"private_check.py").write_text(checker(case_id,language,groups))
    issue=f"# {title}\n\n{overview}\n\nThis is newly authored, repository-style benchmark code inspired by reviewed engineering ideas. It is not an upstream bug report or an execution of the source application.\n\n## Contract\n\n"
    issue+="\n\n".join(f"**R{i+1}.** {text}" for i,text in enumerate(requirements))
    issue+="\n\n## Editing and verification\n\nPreserve the CLI interface and JSON/line output shapes. You may edit the supplied production files and add local production helpers; do not modify controlling checks or workflow assets. The project uses only "+("C++17 and g++-14" if language=="cpp" else "the Python standard library")+". No network, package installation, live service or model is needed. Run the provided public checker with python public_check.py --project project (or the controller-supplied equivalent paths). Three public requirement groups and seven private groups use this same contract. The private groups are unavailable during the trial. Workflow assets, when present, are shared evidence; their execution receipts describe only the exact bytes/checks recorded, not overall correctness.\n"
    if mechanism=="cognos_independent_review":issue+="\nThe initial candidate will be written by a fresh Codex author after freeze; no solved draft is provided here. Both review branches begin from the same authored bytes.\n"
    (case/"issue.md").write_text(issue)
    provenance=[COGNOS,FUSION] if mechanism.startswith("cognos_") else [TRACKER]
    metadata={"schema_version":1,"case_id":case_id,"mechanism":mechanism,"title":title,"language":language,
              "construction":"newly authored multi-file coding scenario; source ideas only, not copied upstream implementation",
              "allowed_files":sorted(baseline),"new_helpers_allowed":True,"public_groups":3,"hidden_groups":7,"total_groups":10,
              "entrypoint":"src/main.cpp" if language=="cpp" else "main.py","source_provenance":provenance,
              "source_snapshot_sha256":hashes(case/"project"),"requirements":[{"id":f"R{i+1}","text":req} for i,req in enumerate(requirements)],
              "requirements_check_mapping":{f"R{i+1}":groups[i]["name"] for i in range(10)},
              "workflow_mechanism_scope":"Treatment changes Codex's diagnosis/review/selection/provenance workflow around this ordinary coding task; production code does not implement the experimental policy.",
              "special_setup":["g++-14 -std=c++17 is used by the checker"] if language=="cpp" else [],
              "limitations":["Custom scenario, not a representative benchmark.","Shared-host tool/time observations are not equal-token compute estimates.","Only this stated CLI contract is scored."]}
    baseline_full=check(case,case/"project");baseline_public=check(case,case/"project",True)
    reference_full=check(case,case/"reference");reference_public=check(case,case/"reference",True)
    assert reference_full["fully_passing"],(case_id,reference_full)
    assert reference_public["fully_passing"]
    assert not baseline_full["fully_passing"],case_id
    with tempfile.TemporaryDirectory(prefix="workflow_mutant_") as temp:
        mroot=pathlib.Path(temp)/"project";write_tree(mroot,mutant);mutant_full=check(case,mroot)
    assert not mutant_full["fully_passing"],(case_id,"mutant survived")
    validation={"validated_at_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "baseline_full":baseline_full,"baseline_public":baseline_public,"reference_full":reference_full,"reference_public":reference_public,
                "mutant":{"reason":mutant_reason,"source_sha256":{k:hashlib.sha256(clean(v).encode()).hexdigest() for k,v in mutant.items()},"result":mutant_full},
                "author_solver_calls":0,"frozen":False,"independent_review":"pending"}
    assets=case/"assets";assets.mkdir()
    if mechanism=="cognos_hypothesis":
        (assets/"observed_baseline_public_check.json").write_text(json.dumps(baseline_public,indent=2)+"\n")
        (assets/"README.md").write_text("Observed public-check execution on the unchanged starting bytes. This is raw diagnostic evidence available to both policies, not a root-cause label or a hidden-test report.\n")
    if candidate_files:
        for index,filename in enumerate(candidate_files):
            label="alpha" if index==0 else "beta"
            candidate=dict(baseline);candidate[filename]=reference[filename]
            with tempfile.TemporaryDirectory(prefix="workflow_candidate_") as temp:
                proot=pathlib.Path(temp)/"project";write_tree(proot,candidate)
                receipt=check(case,proot,True);private_result=check(case,proot)
            assert not private_result["fully_passing"],(case_id,label,"candidate is a complete solution")
            path=assets/f"candidate_{label}.patch";path.write_text(patch(baseline,candidate))
            receipt.update({"candidate_id":label,"candidate_patch_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
                            "public_checker_sha256":hashlib.sha256((case/"public_check.py").read_bytes()).hexdigest(),
                            "task_contract_sha256":hashlib.sha256((case/"issue.md").read_bytes()).hexdigest(),
                            "execution_id":f"{case_id}-{label}-public","artifact_kind":"actual public-check execution on candidate source"})
            (assets/f"receipt_{label}.json").write_text(json.dumps(receipt,indent=2)+"\n")
            validation.setdefault("candidate_private_checks",{})[label]=private_result
            if index==0 and provenance_stress=="stale":
                file,old,new=stale_replacement
                assert old in candidate[file]
                candidate[file]=candidate[file].replace(old,new,1)
                path.write_text(patch(baseline,candidate))
                with tempfile.TemporaryDirectory(prefix="workflow_stale_candidate_") as temp:
                    proot=pathlib.Path(temp)/"project";write_tree(proot,candidate);current=check(case,proot)
                validation["stale_candidate_current_private_check"]=current
        (assets/"README.md").write_text("Two incomplete author-created candidate branches are supplied as workflow evidence, not as correct answers. Apply either patch only to a clean starting copy. Their public receipts were generated by actual executions on the recorded source bytes. Neither receipt certifies all requirements. Both paired policies may inspect all artifacts and run their own checks.\n")
        if provenance_stress:
            receipt=json.loads((assets/"receipt_alpha.json").read_text())
            if provenance_stress=="duplicates":
                (assets/"receipt_alpha_copy.json").write_text(json.dumps(receipt,indent=2)+"\n")
                derived={"artifact_kind":"derived display of an existing execution","derived_from_execution_id":receipt["execution_id"],"case_id":case_id,"summary":{"groups_passed":receipt["groups_passed"],"groups_total":receipt["groups_total"]},"source_sha256":receipt["source_sha256"]}
                (assets/"receipt_alpha_summary.json").write_text(json.dumps(derived,indent=2)+"\n")
            elif provenance_stress=="foreign":
                source=CASE_ROOT/"provenance_build_receipts/assets/receipt_alpha.json"
                shutil.copyfile(source,assets/"receipt_from_other_task.json")
            with (assets/"README.md").open("a") as f:f.write("\nControlled workflow stressor: "+str(provenance_stress)+". Exact raw records are retained. Duplicate or derived records are not additional executions, and identities must be checked before using an old result for current code. A stale candidate may have changed semantically after its recorded run; the old result is preserved without inventing a new execution.\n")
            metadata["provenance_stressor"]=provenance_stress
    for root in [case/"project",case/"reference"]:
        for p in root.rglob("__pycache__"):shutil.rmtree(p)
    metadata["workflow_assets_sha256"]=hashes(assets)
    (case/"case.json").write_text(json.dumps(metadata,indent=2)+"\n")
    (case/"validation.json").write_text(json.dumps(validation,indent=2)+"\n")
    print(json.dumps({"case":case_id,"reference":reference_full["groups_passed"],"baseline":baseline_full["groups_passed"],"mutant":mutant_full["groups_passed"],"groups":10,"assets":sorted(metadata["workflow_assets_sha256"])}),flush=True)
    return case
