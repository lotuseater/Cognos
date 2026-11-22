#!/usr/bin/env python3
"""Create public-only WizardErasmus task workspaces from the frozen source."""
from __future__ import annotations
import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess

HERE=pathlib.Path(__file__).resolve().parent
CONDITIONS=("baseline","graphify","serena","contracts")

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def verify_source(source,manifest):
    for row in manifest["files"]:
        p=source/row["path"];data=p.read_bytes()
        blob=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
        if len(data)!=row["expected_bytes"] or blob!=row["git_blob_sha"] or hashlib.sha256(data).hexdigest()!=row["sha256"]:
            raise ValueError(f"Source identity mismatch: {row['path']}")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root",required=True)
    parser.add_argument("--source")
    parser.add_argument("--condition",choices=CONDITIONS,action="append")
    parser.add_argument("--task",action="append")
    args=parser.parse_args()
    public=json.loads((HERE/"public_manifest.json").read_text())
    source_manifest=json.loads((HERE/"source_manifest.json").read_text())
    frozen=json.loads((HERE/"freeze_manifest.json").read_text())
    if frozen["status"]!="frozen_before_solver_launch":
        raise ValueError("Fixture has not been frozen")
    for row in frozen["public_files"]:
        if digest(HERE/row["path"])!=row["sha256"]:
            raise ValueError(f"Public fixture hash mismatch: {row['path']}")
    source=pathlib.Path(args.source or source_manifest["snapshot_root"]).resolve()
    verify_source(source,source_manifest)
    selected=[t for t in public["tasks"] if not args.task or t["id"] in args.task]
    if args.task and set(args.task)-{t["id"] for t in selected}:
        raise ValueError("Unknown task requested")
    output=pathlib.Path(args.output_root).resolve()
    copies=[]
    for condition in args.condition or CONDITIONS:
        for task in selected:
            dest=output/condition/task["id"]
            if dest.exists():
                raise FileExistsError(f"Refusing to replace existing trial directory: {dest}")
            dest.mkdir(parents=True)
            for row in source_manifest["files"]:
                target=dest/row["path"];target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(source/row["path"],target)
            config=dest/".serena";config.mkdir()
            (config/"project.yml").write_text("project_name: wizard_codex_trial\nlanguages:\n- python\nencoding: utf-8\nread_only: true\n")
            bench=dest/"_benchmark";bench.mkdir()
            shutil.copyfile(HERE/task["issue_spec"],bench/"ISSUE.md")
            shutil.copyfile(HERE/task["issue_spec"],dest/"TASK.md")
            shutil.copyfile(HERE/task["public_check"],bench/"public_check.py")
            public_source={k:v for k,v in source_manifest.items() if k!="snapshot_root"}
            (dest/"SOURCE_MANIFEST.json").write_text(json.dumps(public_source,indent=2)+"\n")
            task_metadata={k:v for k,v in task.items() if k not in ("issue_spec","public_check")}
            task_metadata.update({"condition":condition,"repository":public["repository"],"source_commit":public["source_commit"],"issue_sha256":digest(bench/"ISSUE.md"),"public_check_sha256":digest(bench/"public_check.py"),"fixture_freeze_sha256":digest(HERE/"freeze_manifest.json"),"public_check_command":"python _benchmark/public_check.py --project ."})
            (bench/"TASK_METADATA.json").write_text(json.dumps(task_metadata,indent=2)+"\n")
            verify_source(dest,source_manifest)
            actual={p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()}
            expected={r["path"] for r in source_manifest["files"]}|{"SOURCE_MANIFEST.json","TASK.md",".serena/project.yml","_benchmark/ISSUE.md","_benchmark/public_check.py","_benchmark/TASK_METADATA.json"}
            if actual!=expected:
                raise ValueError("Unexpected file in public-only trial copy")
            subprocess.run(["git","init","--quiet",str(dest)],check=True,capture_output=True)
            subprocess.run(["git","add","--all"],cwd=dest,check=True,capture_output=True)
            subprocess.run(["git","-c","user.name=Codex trial fixture","-c","user.email=codex-trial@local.invalid","-c","commit.gpgsign=false","commit","--quiet","-m","Frozen WizardErasmus task snapshot"],cwd=dest,check=True,capture_output=True)
            head=subprocess.run(["git","rev-parse","HEAD"],cwd=dest,text=True,capture_output=True,check=True).stdout.strip()
            copies.append({"condition":condition,"task":task["id"],"path":str(dest),"file_count":len(actual),"local_initial_commit":head,"source_git_blobs_verified":True,"private_or_reference_files_copied":False})
    receipt={"fixture_freeze_sha256":digest(HERE/"freeze_manifest.json"),"source_commit":public["source_commit"],"copies":copies}
    (output/"preparation_receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print(json.dumps(receipt,indent=2))

if __name__=="__main__":
    main()
