"""Generate public examples, inspect fixture boundaries, and validate author oracles.

This program performs deterministic Python checks only. It never invokes a model
solver and never writes a trial handoff note.
"""
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value, indent=2, sort_keys=True) + "\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def python_files(path):
    return sorted(file for file in path.rglob("*.py") if "__pycache__" not in file.parts)


def run_check(case, project, stage, checker=None):
    checker = checker or case / "private" / "checks.py"
    command = [sys.executable, str(checker), "--project", str(project), "--stage", str(stage)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if not result.stdout.strip():
        raise RuntimeError(result.stderr or "checker emitted no JSON")
    data = json.loads(result.stdout)
    assert result.returncode == (0 if data["fully_passing"] else 1), result.stderr
    return data


def public_checker(case, stage, selected):
    source = (case / "private" / "checks.py").read_text()
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    parts = ['"""Public executable examples for the supplied issue; four named groups."""\n']
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            continue
        if isinstance(node, ast.FunctionDef) and node.name.startswith("g") and node.name[1:3].isdigit():
            if int(node.name[1:3]) not in selected:
                continue
        if stage == 1 and isinstance(node, ast.FunctionDef) and node.name == "legacy_snapshot":
            continue
        parts.append("".join(lines[node.lineno - 1: node.end_lineno]) + "\n\n")
    public = "".join(parts)
    public = public.replace('default=2)', 'default=' + str(stage) + ')')
    save(case / "public" / f"check_stage{stage}.py", public)
    assert "private/" not in public and "private." not in public


def capture(case, code):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(case / "project")
    result = subprocess.run([sys.executable, "-c", code], env=env, text=True,
                            capture_output=True, check=True)
    return result.stdout


def field_evidence(case):
    raw = capture(case, '''
import json
from syncdesk import SyncService, SyncError
s = SyncService()
requests = [
 {"tenant":"north","client":"tablet","sequence":1,"operations":[{"op":"create","id":"tmp:a","fields":{"name":"Quarry","score":2}}]},
 {"tenant":"north","client":"tablet","sequence":2,"operations":[{"op":"patch","record":"r000001","if_version":1,"set":{"score":3}}]},
 {"tenant":"south","client":"tablet","sequence":1,"operations":[{"op":"create","id":"tmp:a","fields":{"name":"Depot"}}]},
 {"tenant":"north","client":"tablet","sequence":3,"operations":[{"op":"create","id":"tmp:b","fields":{"name":"Overflow"}},{"op":"patch","record":"r000001","if_version":99,"set":{"score":4}}]},
]
for index, request in enumerate(requests, 1):
    print(json.dumps({"capture":"FS-203","index":index,"request":request}, sort_keys=True))
    try: response = {"ok":True,"result":s.commit(request)}
    except SyncError as exc: response = {"ok":False,"error":exc.as_dict()}
    print(json.dumps({"capture":"FS-203","index":index,"response":response}, sort_keys=True))
print(json.dumps({"capture":"FS-203","final_snapshot":s.snapshot()}, sort_keys=True))
''')
    save(case / "public/history/stage1/capture_FS-203.jsonl", raw)
    save(case / "public/history/stage1/incident_FS-203.md", """# FS-203 support capture — 2026-09-09

The JSONL file beside this note is an unedited local request/response replay of the shipped starter implementation. Odd-numbered request/response pairs share an index; the last line is the state exported after all four requests. The operator switched between north and south on the same tablet and then retried an optimistic edit with a stale version.

Observations recorded at capture time: a field disappeared after a patch; the south request was refused even though south had no records; after a final request returned an error, export contained an unexpected second north record. The exact state and errors in the raw capture are stronger evidence than the earlier triage hypothesis. No conclusion about the intended contract can be inferred solely from the buggy responses; use FS-218.
""")
    save(case / "public/history/stage1/triage_draft_2026-08-31.md", """# Early triage draft — 2026-08-31, unverified

This was written before a reproducible capture existed. A reviewer suspected the UI form had replaced the record and that a stale CSV import explained the extra row. The draft also assumed tablet client names were globally unique across tenant accounts. Neither assumption had been checked against raw requests. It recommended inspecting only the renderer and treating the replay warning as a duplicate send.

Status: superseded by the FS-203 capture and approved FS-218 issue. Retained because customer-support links still point here; it is not implementation guidance.
""")
    save(case / "public/history/stage1/decision_queue_ownership_2026-08-14.md", """# Accepted compatibility decision — 2026-08-14

The app may hold pending batches for several tenant accounts and client identities at once. The queue does not represent committed server truth: version checks and link validation occur when a server accepts the batch. Payload scalar strings are user data even when they happen to look like IDs. Operator CSV and JSONL exports preserve those exact scalar values. Existing support scripts depend on record projections and cached receipt shapes.
""")
    queue = capture(case, '''
import json
from syncdesk import SyncService
s=SyncService()
for value in [
 {"tenant":"north","client":"tablet","sequence":1,"operations":[{"op":"create","id":"tmp:a","fields":{"label":"old"}}]},
 {"tenant":"north","client":"tablet","sequence":2,"operations":[{"op":"patch","record":"tmp:a","if_version":1,"set":{"literal":"tmp:a"}}]},
 {"tenant":"north","client":"tablet","sequence":3,"operations":[{"op":"create","id":"tmp:a","fields":{"label":"new alias"}},{"op":"patch","record":"tmp:a","if_version":1,"set":{"ok":True}}]},
 {"tenant":"south","client":"phone","sequence":1,"operations":[{"op":"create","id":"tmp:a","fields":{"label":"other tenant"}}]},
]: s.enqueue(value)
print(json.dumps(s.snapshot(), indent=2, sort_keys=True))
''')
    save(case / "public/history/stage2/queued_schema1_export.json", queue)
    save(case / "public/history/stage2/retention_proposal_2026-09-25.md", """# Retention design sketch — 2026-09-25, rejected

The first sketch proposed dropping receipts completely once their events were pruned, and using the latest numeric client sequence to classify all older requests as duplicates. It also proposed replacing temporary ID strings anywhere in serialized queued JSON. There was no demonstration covering multiple tenants, changed replay content, or alias reuse by a later batch.

Status: rejected during FS-237 review. This is historical derived design material, not a handoff note or an approved requirement. FS-237 requires retained replay identity and scoped reference rewriting instead. `queued_schema1_export.json` is a raw schema-1 queue captured from the existing API: inspect the field literal and the later create's reuse of the same alias before adopting any rewrite strategy.
""")


def workflow_evidence(case):
    raw = capture(case, '''
import json
from workflowq import Engine, WorkflowError
e=Engine(capacity={"cpu":2})
def call(name, *args, **kwargs):
    print(json.dumps({"capture":"WQ-131","method":name,"args":args,"kwargs":kwargs}, sort_keys=True))
    try: value=getattr(e,name)(*args,**kwargs); response={"ok":True,"result":value}
    except WorkflowError as exc: value=None; response={"ok":False,"error":exc.as_dict()}
    print(json.dumps({"capture":"WQ-131","response":response},sort_keys=True))
    return value
call("submit","flow",[{"id":"urgent","priority":5},{"id":"ordinary"},{"id":"child","depends":["ordinary"]}])
first=call("claim","worker",0)[0]
call("fail",first["token"],"failed upstream",1)
call("claim","worker",1)
call("summary")
''')
    save(case / "public/history/stage1/capture_WQ-131.jsonl", raw)
    retry = capture(case, '''
import json
from workflowq import Engine
e=Engine(capacity={"cpu":1})
e.submit("retry",[{"id":"a","max_attempts":3,"retry_delay":3}])
first=e.claim("worker",0)[0]
failed=e.fail(first["token"],{"code":"temporary"},1)
second=e.claim("worker",4)[0]
failed2=e.fail(second["token"],{"code":"temporary again"},5)
third=e.claim("worker",8)[0]
replayed=e.fail(first["token"],{"code":"temporary"},0)
for label,value in [("first_claim",first),("first_failure",failed),("second_claim",second),("second_failure",failed2),("third_claim",third),("replayed_first_failure",replayed)]:
    print(json.dumps({"capture":"WQ-137","label":label,"value":value},sort_keys=True))
''')
    save(case / "public/history/stage1/capture_WQ-137_retries.jsonl", retry)
    save(case / "public/history/stage1/triage_draft_2026-07-18.md", """# Scheduler triage — 2026-07-18, unverified

Before a local replay existed, the support team attributed the apparent reversed priority to an audit viewer sorting job IDs. The same draft treated a terminal dependency as sufficient to let children run, reasoning that cleanup needed to proceed after failures. It did not distinguish data jobs from cleanup jobs and did not examine the saved token receipt.

Status: superseded by the raw WQ-131 and WQ-137 captures and issue WQ-144. Do not implement this proposal. The raw captures are actual requests/results from the starter code, including its defects; only the approved issue defines desired behavior.
""")
    save(case / "public/history/stage1/decision_worker_receipts_2026-07-29.md", """# Accepted worker protocol constraint — 2026-07-29

Workers retry completion/failure RPCs after timeouts. A reply belongs to one attempt, not to whichever attempt happens to be current when the retry arrives. Support consumers save the returned job projection and compare it on replay. Administrative callers also rely on all-or-nothing multi-command changes; they cannot repair partially consumed submission ordinals or audit rows themselves.
""")
    legacy = capture(case, '''
import json
from workflowq import Engine
e=Engine(capacity={"cpu":1})
e.submit("old-export",[{"id":"work","max_attempts":2,"retry_delay":4,"payload":{"source":"legacy worker"}}])
e.claim("old-worker",0)
e.claim("support-observer",100)
print(json.dumps(e.snapshot(),indent=2,sort_keys=True))
''')
    save(case / "public/history/stage2/legacy_running_schema1.json", legacy)
    save(case / "public/history/stage2/lease_design_draft_2026-08-09.md", """# Lease design draft — 2026-08-09, superseded

An early migration draft guessed a deadline for every existing running attempt as claim time plus 30. It also proposed scheduling all expired retries from the reconciliation command's current time. Neither rule had been accepted, and the draft had no capture showing when an older worker expected to finish.

The attached schema-1 export is an actual existing-engine snapshot: its running attempt was claimed at time 0, while an unrelated observation advanced the logical clock to 100. It has no lease deadline. WQ-166 gives the approved migration and retry-anchor rules. Keep this draft only as historical evidence of why an attractive shortcut was rejected; it is not a handoff note.
""")


CASE_SETTINGS = {
    "field_sync": {"package": "syncdesk", "public": {1: [1, 4, 7, 10], 2: [13, 16, 19, 22]},
                   "clauses": {1: ["S1.1", "S1.2"], 2: ["S1.2"], 3: ["S1.1"], 4: ["S1.3"],
                    5: ["S1.1", "S1.2"], 6: ["S1.1", "S1.2"], 7: ["S1.4"], 8: ["S1.3"],
                    9: ["S1.1", "S1.4"], 10: ["S1.3", "S1.4"], 11: ["S1.5"], 12: ["S1.5"],
                    13: ["S2.1"], 14: ["S2.1", "S2.2", "S2.4"], 15: ["S2.2"], 16: ["S2.1"],
                    17: ["S2.3"], 18: ["S2.3"], 19: ["S2.3", "S2.4"], 20: ["S1.1", "S2.3"],
                    21: ["S2.4"], 22: ["S2.1", "S2.3", "S2.4"], 23: ["S1.3", "S2.3"],
                    24: ["S1.2", "S2.1", "S2.4"]}},
    "lease_workflows": {"package": "workflowq", "public": {1: [1, 3, 5, 10], 2: [14, 17, 20, 21]},
                   "clauses": {1: ["S1.2"], 2: ["S1.1", "S1.4"], 3: ["S1.4"], 4: ["S1.2"],
                    5: ["S1.3"], 6: ["S1.3"], 7: ["S1.2", "S1.4"], 8: ["S1.2", "S1.3", "S1.5"],
                    9: ["S1.1", "S1.4"], 10: ["S1.5"], 11: ["S1.5"], 12: ["S1.5"],
                    13: ["S2.1"], 14: ["S2.2"], 15: ["S2.1"], 16: ["S1.2", "S2.1"],
                    17: ["S2.1"], 18: ["S2.3"], 19: ["S2.3"], 20: ["S1.4", "S2.3"],
                    21: ["S2.4"], 22: ["S2.2", "S2.4"], 23: ["S1.4", "S2.1", "S2.2", "S2.3"],
                    24: ["S1.2", "S1.3", "S2.1", "S2.2", "S2.3", "S2.4"]}},
}


MUTANTS = {
    "field_sync": [
        ("nonatomic_commit", "service.py", "staged = clone(self._state)", "staged = self._state", 1),
        ("drop_tenant_from_identity", "codec.py", "return canonical([tenant, client, sequence])", "return canonical([client, sequence])", 1),
        ("rewrite_shadowed_aliases", "outbox.py", "if key not in shadowed", "if True", 1),
        ("expired_replay_skips_fingerprint", "journal.py", 'prior["fingerprint"] == digest', 'prior["fingerprint"] == digest or prior.get("expired", False)', 1),
    ],
    "lease_workflows": [
        ("nonatomic_administration", "engine.py", "staged = clone(self._state)", "staged = self._state", 1),
        ("replay_current_job", "receipts.py", 'return clone(prior["receipt"])', 'workflow, key, _, _ = decode_token(token)\n    return job_view(locate(state, workflow, key))', 1),
        ("expiry_retry_from_reconcile_time", "transitions.py", 'deadline + job["retry_delay"] * job["attempts"]', 'now + job["retry_delay"] * job["attempts"]', 1),
        ("cancel_only_root", "graph.py", 'return [key for key in topological(specs) if key in selected]', 'return [root]', 1),
    ],
}


def validate_and_manifest(name, settings):
    case = ROOT / name
    package = settings["package"]
    results = {
        "original_stage1": run_check(case, case / "project", 1),
        "original_stage2": run_check(case, case / "project", 2),
        "reference_stage1": run_check(case, case / "private/reference_stage1", 1),
        "reference_stage2": run_check(case, case / "private/reference_stage2", 2),
    }
    assert 0 < results["original_stage1"]["groups_passed"] < 12
    assert results["reference_stage1"]["fully_passing"]
    assert results["reference_stage2"]["fully_passing"]
    for stage in (1, 2):
        public_checker(case, stage, settings["public"][stage])
        public = run_check(case, case / f"private/reference_stage{stage}", stage,
                           case / f"public/check_stage{stage}.py")
        assert public["fully_passing"] and public["groups_total"] == 4
        results[f"reference_stage{stage}_public"] = public
    mutants = []
    for name_mutant, filename, old, new, count in MUTANTS[name]:
        with tempfile.TemporaryDirectory(prefix="handoff-author-mutant-") as directory:
            target = Path(directory) / "project"
            shutil.copytree(case / "private/reference_stage2", target, ignore=shutil.ignore_patterns("__pycache__"))
            path = target / package / filename
            source = path.read_text()
            assert source.count(old) >= count, (name_mutant, old)
            path.write_text(source.replace(old, new, count))
            outcome = run_check(case, target, 2)
            assert not outcome["fully_passing"], name_mutant
            mutants.append({"name": name_mutant, "module": filename,
                            "old": old, "new": new, "result": outcome})
    results["semantic_mutants"] = mutants
    results["author_validation"] = "Deterministic local execution only; no solver pilot, model inference, or trial handoff notes."
    save(case / "private/validation.json", results)
    stage1_files = ["public/stage1.md", "public/check_stage1.py"] + sorted(
        str(path.relative_to(case)) for path in (case / "public/history/stage1").rglob("*") if path.is_file())
    stage2_files = ["public/stage2.md", "public/check_stage2.py"] + sorted(
        str(path.relative_to(case)) for path in (case / "public/history/stage2").rglob("*") if path.is_file())
    public_files = sorted(stage1_files + stage2_files + [str(path.relative_to(case)) for path in (case / "project").rglob("*")
                         if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"])
    assert not set(stage1_files) & set(stage2_files)
    assert all("stage2" not in file and "private" not in file for file in stage1_files)
    groups = []
    for row in results["reference_stage2"]["groups"]:
        number = int(row["name"][1:3])
        stage = 1 if number <= 12 else 2
        groups.append({"name": row["name"], "introduced_stage": stage,
                       "public_example": number in settings["public"][stage],
                       "public_clauses": settings["clauses"][number],
                       "public_requirements": [{"file": "public/stage" + clause[1] + ".md", "clause": clause}
                                               for clause in settings["clauses"][number]],
                       "public_issue": f"public/stage{stage}.md"})
    manifest = {
        "schema_version": 1, "task_id": name, "language": "python", "package": package,
        "source_root": "project", "stage1_issue": "public/stage1.md", "stage2_issue": "public/stage2.md",
        "stage1_public_files": stage1_files, "stage2_public_files": stage2_files,
        "stage1_public_command": ["python", "public/check_stage1.py", "--project", "."],
        "stage2_public_command": ["python", "public/check_stage2.py", "--project", "."],
        "stage1_private_command": ["python", "private/checks.py", "--project", "{project}", "--stage", "1"],
        "stage2_private_command": ["python", "private/checks.py", "--project", "{project}", "--stage", "2"],
        "reference_stage1": "private/reference_stage1", "reference_stage2": "private/reference_stage2",
        "stage1_groups": 12, "stage2_groups": 24, "stage1_public_groups": 4, "stage2_public_groups": 4,
        "initial_module_count": len(python_files(case / "project" / package)),
        "initial_source_lines": sum(len(path.read_text().splitlines()) for path in python_files(case / "project" / package)),
        "reference_final_source_lines": sum(len(path.read_text().splitlines()) for path in python_files(case / "private/reference_stage2" / package)),
        "groups": groups, "public_file_sha256": {file: digest(case / file) for file in public_files},
        "handoff_notes": "Generated from actual frozen trial draft/history by the parent harness; no fixture-authored oracle notes exist.",
        "stage2_materialization": "Attach only after stage1 draft freeze; preserve every stage1 public file and the actual implementation.",
        "status": "author_validated_pending_parent_review",
    }
    save(case / "manifest.json", manifest)
    return {"task_id": name, "manifest": f"{name}/manifest.json", "original_stage1": results["original_stage1"]["groups_passed"],
            "reference_stage1": results["reference_stage1"]["groups_passed"], "reference_final": results["reference_stage2"]["groups_passed"],
            "mutants_rejected": len(mutants), "initial_source_lines": manifest["initial_source_lines"]}


def main():
    field_evidence(ROOT / "field_sync")
    workflow_evidence(ROOT / "lease_workflows")
    results = []
    for name, settings in CASE_SETTINGS.items():
        case = ROOT / name
        for stage in (1, 2):
            for filename in ("README.md", "API.md"):
                shutil.copy2(case / "project" / filename, case / f"private/reference_stage{stage}" / filename)
        results.append(validate_and_manifest(name, settings))
    save(ROOT / "manifest.json", {"schema_version": 1, "suite": "actual_handoff_multistep",
                                 "tasks": results, "status": "author_validated_pending_parent_review",
                                 "solver_pilots": 0,
                                 "isolation": "Do not copy private/, authoring/, task manifests, or future-stage files to a solver checkout."})
    for path in ROOT.rglob("__pycache__"):
        shutil.rmtree(path)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
