"""Refresh only this author's pre-freeze metadata and verify real evidence identities."""
from __future__ import annotations
import datetime,hashlib,json,pathlib,shutil,subprocess,tempfile
HERE=pathlib.Path(__file__).resolve().parent
ROOT=HERE.parents[1]
CRITICAL={
"hypothesis_retry_dispatch_cpp":[2,4,5,6,8],"hypothesis_atomic_config_cpp":[2,3,4,5,8],"hypothesis_reservation_ledger_cpp":[2,3,4,5,6,8],
"review_event_outbox":[2,4,5,10],"review_workspace_manifest":[4,5,6,7,8],"review_paginated_sync":[3,4,5,6,7,10],
"selection_migration_gate":[3,4,6,8,9],"selection_cache_promotion":[1,2,3,5,8,9],"selection_router_promotion":[4,7,8,9,10],
"provenance_build_receipts":[4,5,6,7,8],"provenance_dataset_reports":[4,5,6,7,8,9],"provenance_patch_evidence":[2,3,4,5,6]}
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    summary=[];identities=[]
    for cid,critical in CRITICAL.items():
        case=ROOT/"cases"/cid;metadata_path=case/"case.json"
        metadata=json.loads(metadata_path.read_text());validation=json.loads((case/"validation.json").read_text())
        previous={g["name"]:g["passed"] for g in validation["baseline_full"]["groups"]}
        metadata["requirement_groups"]=[{"name":g["name"],"requirement_ids":g["requirement_ids"],"visibility":"public" if i<3 else "hidden","baseline_passed":previous[g["name"]],"empirical_baseline_split":"previously_passing_groups" if previous[g["name"]] else "previously_failing_groups","critical_invariant":i+1 in critical} for i,g in enumerate(validation["reference_full"]["groups"])]
        metadata["classification_method"]="baseline_passed is measured separately from semantic requirement kind. The empirical previously-passing/failing split is not assumed to establish preservation/new-behavior semantics. No arbitrary weights are used."
        metadata["quality_metrics"]={"objective":["complete-task success","unweighted requirement groups passed","previously_passing_groups retained","critical invariant failures","source-integrity and allowed-scope compliance"],"arbitrary_weighted_score":False,"performance_workload":"Deterministic CLI scenarios are functional checks, not an application-throughput benchmark. Checker elapsed includes subprocesses and C++ compilation; it is not solver inference latency."}
        metadata["limitations"].append("The checker compares exact JSON value types (booleans are distinct from numbers). CLI-only checks observe serialized output/state preservation; they do not directly prove alias isolation or nonmutation of in-process caller objects.")
        metadata_path.write_text(json.dumps(metadata,indent=2)+"\n")
        if "candidate_private_checks" in validation:
            for label in ("alpha","beta"):
                patch=case/"assets"/f"candidate_{label}.patch";receipt=json.loads((case/"assets"/f"receipt_{label}.json").read_text())
                with tempfile.TemporaryDirectory(prefix="workflow_identity_") as temp:
                    project=pathlib.Path(temp)/"project";shutil.copytree(case/"project",project)
                    check=subprocess.run(["git","apply","--check",str(patch)],cwd=project,text=True,capture_output=True);assert check.returncode==0,(cid,label,check.stderr)
                    subprocess.run(["git","apply",str(patch)],cwd=project,check=True,capture_output=True)
                    actual={p.relative_to(project).as_posix():sha(p) for p in sorted(project.rglob("*")) if p.is_file() and p.suffix in (".py",".cpp",".h",".hpp") and "__pycache__" not in p.parts}
                stale=cid=="provenance_dataset_reports" and label=="alpha"
                source_match=actual==receipt["source_sha256"];patch_match=sha(patch)==receipt["candidate_patch_sha256"]
                assert source_match != stale and patch_match != stale
                assert receipt["source_sha256"]==validation["candidate_private_checks"][label]["source_sha256"]
                assert receipt["public_checker_sha256"]==sha(case/"public_check.py")
                assert receipt["task_contract_sha256"]==sha(case/"issue.md")
                identities.append({"case_id":cid,"candidate":label,"patch_applies_to_exact_start":True,"current_source_matches_recorded_execution":source_match,"patch_file_matches_receipt":patch_match,"expected_controlled_stale_artifact":stale,"receipt_matches_actually_executed_candidate_source":True,"public_checker_identity_matches":True,"contract_identity_matches":True})
            validation["candidate_identity_verification"]=[x for x in identities if x["case_id"]==cid]
            (case/"validation.json").write_text(json.dumps(validation,indent=2)+"\n")
        assert validation["reference_full"]["fully_passing"] and validation["reference_public"]["fully_passing"]
        assert not validation["baseline_full"]["fully_passing"] and not validation["mutant"]["result"]["fully_passing"]
        summary.append({"case_id":cid,"mechanism":metadata["mechanism"],"language":metadata["language"],"reference_groups_passed":validation["reference_full"]["groups_passed"],"baseline_groups_passed":validation["baseline_full"]["groups_passed"],"mutant_groups_passed":validation["mutant"]["result"]["groups_passed"],"groups_total":10,"previously_passing_groups":sum(previous.values()),"critical_group_count":len(critical),"candidate_receipts":len(validation.get("candidate_private_checks",{})),"case_metadata_sha256":sha(metadata_path),"validation_sha256":sha(case/"validation.json")})
    assets=ROOT/"cases/provenance_build_receipts/assets";raw=(assets/"receipt_alpha.json").read_bytes()
    assert raw==(assets/"receipt_alpha_copy.json").read_bytes()
    rec=json.loads(raw);derived=json.loads((assets/"receipt_alpha_summary.json").read_text())
    assert derived["derived_from_execution_id"]==rec["execution_id"]
    assert derived["summary"]=={k:rec[k] for k in ("groups_passed","groups_total")}
    assert raw==(ROOT/"cases/provenance_patch_evidence/assets/receipt_from_other_task.json").read_bytes()
    identity={"recorded_at_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"candidate_checks":identities,"duplicate_receipt_is_exact_copy":True,"derived_summary_references_same_actual_execution":True,"foreign_receipt_is_exact_original_from_other_task":True,"no_execution_result_fabricated":True}
    (HERE/"identity_checks.json").write_text(json.dumps(identity,indent=2)+"\n")
    readiness={"status":"author_validated_pending_independent_review_and_controller_freeze","case_count":12,"reference_groups_passed":sum(x["reference_groups_passed"] for x in summary),"groups_total":120,"baseline_complete_tasks":0,"baseline_groups_passed":sum(x["baseline_groups_passed"] for x in summary),"mutants_rejected":12,"author_solver_calls":0,"case_json_controller_only":"Contains private group mapping and measured baseline booleans; solver copies must use SCHEMA's explicit project/issue/public_check/assets allowlist.","cases":summary}
    (HERE/"readiness.json").write_text(json.dumps(readiness,indent=2)+"\n")
    (HERE/"readiness_draft.json").unlink(missing_ok=True)
    print(json.dumps({k:v for k,v in readiness.items() if k!="cases"},indent=2))
if __name__=="__main__":main()
