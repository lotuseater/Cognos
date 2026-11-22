#!/usr/bin/env python3
"""Freeze and grade completed public-only Codex trials. Controller-only tool.

Requires all four FINAL.json submissions before reading any private assessment.
Checks source and controlling public-file integrity, retains patches and receipts,
and reports functional success separately from reported budget compliance.
This does not make the shared filesystem an adversarial isolation boundary.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "tests/fixtures/codex_agent_tasks"
CONDITIONS = ("baseline", "graphify", "serena", "contracts")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--grading-timeout", type=float, default=60)
    args = parser.parse_args()
    root, output = args.trial_root.resolve(), args.output.resolve()
    finals = {c: root / c / "FINAL.json" for c in CONDITIONS}
    missing = [str(p) for p in finals.values() if not p.is_file()]
    if missing:
        parser.error("All submissions must be frozen first: " + ", ".join(missing))
    if output.exists():
        parser.error("Output must be new; refusing to overwrite assessment")
    public = json.loads((FIXTURE / "public_manifest.json").read_text())
    source = json.loads((FIXTURE / "source_manifest.json").read_text())
    preparation = json.loads((root / "preparation_receipt.json").read_text())
    freeze_manifest = json.loads((FIXTURE / "freeze_manifest.json").read_text())
    if digest(FIXTURE / "freeze_manifest.json") != preparation["fixture_freeze_sha256"]:
        parser.error("Fixture freeze identity changed after trial preparation")
    for item in freeze_manifest["public_files"] + freeze_manifest["private_files"]:
        if digest(FIXTURE / item["path"]) != item["sha256"]:
            parser.error("Frozen fixture file changed: " + item["path"])
    initial = {(r["condition"], r["task"]): r["local_initial_commit"]
               for r in preparation["copies"]}
    frozen_files = {r["path"]: r["sha256"] for r in source["files"]}
    output.mkdir(parents=True)
    for condition, path in finals.items():
        shutil.copyfile(path, output / (condition + "_FINAL.json"))

    # Freeze all candidates and integrity findings before starting any grading.
    frozen = []
    for condition in CONDITIONS:
        for task in public["tasks"]:
            task_id = task["id"]
            project = root / condition / task_id
            dest = output / condition / task_id
            dest.mkdir(parents=True)
            allowed = set(task["editable_files"])
            parents = {str(Path(p).parent) for p in allowed}
            hashes, changes, violations, administrative_changes = {}, [], [], []
            for rel, original in frozen_files.items():
                path = project / rel
                current = digest(path) if path.is_file() else None
                hashes[rel] = current
                if current != original:
                    changes.append(rel)
                    if rel not in allowed:
                        violations.append("Changed disallowed original: " + rel)
            protected = {
                "_benchmark/ISSUE.md": FIXTURE / task["issue_spec"],
                "TASK.md": FIXTURE / task["issue_spec"],
                "_benchmark/public_check.py": FIXTURE / task["public_check"],
            }
            for rel, expected in protected.items():
                path = project / rel
                if not path.is_file() or digest(path) != digest(expected):
                    violations.append("Changed controlling public input: " + rel)
            tracked_changes = subprocess.run(
                ["git", "diff", "--name-only", initial[(condition, task_id)]],
                cwd=project, capture_output=True, text=True, check=True,
            ).stdout.splitlines()
            for rel in tracked_changes:
                # Serena serializes its generated configuration with default
                # comments/options. This is tooling state, not source under test.
                if rel == ".serena/project.yml":
                    content = (project / rel).read_text()
                    same_core = all(re.search(pattern, content, re.MULTILINE) for pattern in (
                        r"^project_name: wizard_codex_trial$", r"^languages:\n- python$",
                        r"^encoding: utf-8$", r"^read_only: true$"))
                    if same_core:
                        administrative_changes.append({"path": rel, "sha256": digest(project / rel),
                            "reason": "Serena serialized generated configuration; project/language/encoding/read-only settings preserved"})
                        continue
                permitted_helper = (rel not in frozen_files and rel.endswith(".py")
                                    and str(Path(rel).parent) in parents)
                if rel not in allowed and not permitted_helper and not rel.startswith("_benchmark/work/"):
                    message = "Changed disallowed tracked file: " + rel
                    if message not in violations:
                        violations.append(message)
            original_names = set(frozen_files)
            for path in project.rglob("*.py"):
                rel = path.relative_to(project).as_posix()
                if rel in original_names or rel.startswith(("_benchmark/", ".serena/", ".git/")):
                    continue
                if "__pycache__" in path.parts:
                    continue
                hashes[rel] = digest(path)
                changes.append(rel)
                if str(Path(rel).parent) not in parents:
                    violations.append("New Python source outside allowed helper directory: " + rel)
                else:
                    target = dest / "new_helpers" / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, target)
            patch = subprocess.run(
                ["git", "diff", "--binary", initial[(condition, task_id)], "--", *sorted(allowed)],
                cwd=project, capture_output=True, check=True,
            ).stdout
            (dest / "candidate.patch").write_bytes(patch)
            receipt = project / "_benchmark/work/receipt.json"
            if receipt.is_file():
                shutil.copyfile(receipt, dest / "solver_receipt.json")
            else:
                violations.append("Missing solver receipt")
            row = {
                "condition": condition, "task": task_id, "project": str(project),
                "initial_local_commit": initial[(condition, task_id)],
                "source_hashes": hashes, "changed_production_files": sorted(changes),
                "integrity_violations": violations,
                "administrative_changes": administrative_changes,
                "receipt_sha256": digest(receipt) if receipt.is_file() else None,
                "patch_sha256": digest(dest / "candidate.patch"),
            }
            save(dest / "freeze.json", row)
            frozen.append(row)
    save(output / "candidates_frozen_before_grading.json", {
        "frozen_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "fixture_freeze_sha256": digest(FIXTURE / "freeze_manifest.json"),
        "source_commit": public["source_commit"], "candidates": frozen,
    })

    results = []
    for row in frozen:
        condition, task_id = row["condition"], row["task"]
        dest, project = output / condition / task_id, Path(row["project"])
        command = [sys.executable, str(REPO / "tools/codex_agent_grader.py"),
                   "--project", str(project), "--task", task_id,
                   "--result", str(dest / "assessment.json")]
        timed_out = False
        try:
            proc = subprocess.run(command, cwd=REPO, capture_output=True,
                                  timeout=args.grading_timeout)
            stdout, stderr, returncode = proc.stdout, proc.stderr, proc.returncode
        except subprocess.TimeoutExpired as exc:
            stdout, stderr, returncode = exc.stdout or b"", exc.stderr or b"", None
            timed_out = True
        (dest / "grading.stdout.txt").write_bytes(stdout)
        (dest / "grading.stderr.txt").write_bytes(stderr)
        assessment = json.loads((dest / "assessment.json").read_text()) if (dest / "assessment.json").is_file() else {}
        unchanged = all((project / rel).is_file() and digest(project / rel) == value
                        for rel, value in row["source_hashes"].items() if value is not None)
        result = {
            "condition": condition, "task": task_id,
            "groups_passed": assessment.get("groups_passed", 0), "groups_total": 12,
            "functional_pass": bool(assessment.get("fully_passing", False)) and returncode == 0,
            "source_integrity_pass": not row["integrity_violations"] and unchanged,
            "source_unchanged_during_grading": unchanged,
            "integrity_violations": row["integrity_violations"],
            "grading_returncode": returncode, "grading_timed_out": timed_out,
            "receipt": str(dest / "solver_receipt.json"),
            "assessment": str(dest / "assessment.json"),
        }
        result["valid_functional_pass"] = result["functional_pass"] and result["source_integrity_pass"]
        save(dest / "result.json", result)
        results.append(result)
    summary = {c: {
        "scheduled_tasks": 6,
        "valid_functional_passes": sum(r["valid_functional_pass"] for r in results if r["condition"] == c),
        "groups_passed": sum(r["groups_passed"] for r in results if r["condition"] == c),
        "groups_total": 72,
        "integrity_passes": sum(r["source_integrity_pass"] for r in results if r["condition"] == c),
    } for c in CONDITIONS}
    save(output / "summary.json", {
        "schema_version": 1, "summary": summary, "results": results,
        "budget_note": "Budget and actual tool-use compliance require a separate audit of retained solver worklogs; these counts are functional outcomes.",
        "finished_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    })
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
