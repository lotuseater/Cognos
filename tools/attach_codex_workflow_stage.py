#!/usr/bin/env python3
"""Attach frozen measured drafts or notes without inspecting private grades."""
from __future__ import annotations
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def commit(path):
    subprocess.run(["git", "add", "."], cwd=path, check=True)
    subprocess.run(["git", "-c", "user.name=Experiment Controller", "-c",
                    "user.email=experiment@localhost", "commit", "-q", "-m",
                    "Attach frozen measured upstream stage"], cwd=path, check=True)
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=path, text=True).strip()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--control", required=True, type=Path)
    p.add_argument("--stage", required=True, choices=["review", "memory"])
    args = p.parse_args()
    control = args.control.resolve()
    manifest = read(control/"manifest.json")
    trial, logs = Path(manifest["trial_root"]), Path(manifest["log_root"])
    output = control/(args.stage+"_attachment.json")
    if output.exists():
        raise SystemExit("Refusing to overwrite an attached stage")
    if args.stage == "review":
        pairs = [("cognos_independent_review", "shared_draft", "author_review"),
                 ("cognos_independent_review", "shared_draft", "independent_review")]
    else:
        pairs = [("codex_task_memory", "generic_note", "generic_memory"),
                 ("codex_task_memory", "structured_note", "structured_memory")]
    # All upstream stages and all target clocks must be ready before any mutation.
    for mechanism, source_condition, target_condition in pairs:
        cfg = read(control/f"{mechanism}__{source_condition}.json")
        if not (trial/mechanism/source_condition/"FINAL.json").is_file():
            raise SystemExit("Upstream FINAL.json missing: "+source_condition)
        for name in cfg["task_order"]:
            if (logs/mechanism/target_condition/name/"state.json").exists():
                raise SystemExit("Downstream solver already started")
            source = trial/mechanism/source_condition/name
            receipt = read(source/"_benchmark/work/receipt.json")
            if not receipt.get("frozen"):
                raise SystemExit("Unfrozen upstream task")
            for rel, value in receipt["final_source_hashes"].items():
                if sha(source/rel) != value:
                    raise SystemExit("Upstream source changed after freeze")
            if args.stage == "memory":
                note = source/"_benchmark/work/handoff.txt"
                if not note.is_file():
                    raise SystemExit("Measured note missing")
    records = []
    for mechanism, source_condition, target_condition in pairs:
        cfg = read(control/f"{mechanism}__{source_condition}.json")
        for name in cfg["task_order"]:
            source = trial/mechanism/source_condition/name
            target = trial/mechanism/target_condition/name
            receipt_path = source/"_benchmark/work/receipt.json"
            receipt = read(receipt_path)
            record = {"case_id": name, "source_condition": source_condition,
                      "target_condition": target_condition,
                      "upstream_receipt": str(receipt_path),
                      "upstream_receipt_sha256": sha(receipt_path)}
            if args.stage == "review":
                source_paths = receipt["final_source_hashes"]
                for path in (target/"project").rglob("*"):
                    if path.is_file() and path.relative_to(target).as_posix() not in source_paths:
                        path.unlink()
                for rel, value in source_paths.items():
                    if not rel.startswith("project/"):
                        raise SystemExit("Unexpected draft source path")
                    dest = target/rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source/rel, dest)
                    assert sha(dest) == value
                checks = [r for r in receipt["operation_log"] if r["controlling_public_check"]]
                provenance = {"shared_draft_source_sha256": source_paths,
                              "last_public_result": checks[-1].get("public_result") if checks else None,
                              "last_public_check_matches_source": receipt["final_public_check_matches_source"],
                              "upstream_receipt_sha256": sha(receipt_path),
                              "limitation": "Actual initial Codex draft; no private correctness label"}
                write(target/"_benchmark/draft_provenance.json", provenance)
                record["shared_draft_source_sha256"] = source_paths
            else:
                note = source/"_benchmark/work/handoff.txt"
                shutil.copyfile(note, target/"_benchmark/handoff.txt")
                chars = len(note.read_text())
                record.update(note_sha256=sha(note), note_characters=chars,
                              character_limit=1200, length_compliant=chars <= 1200)
                write(target/"_benchmark/note_provenance.json",
                      {k:v for k,v in record.items() if k != "upstream_receipt"})
            record["attached_git_commit"] = commit(target)
            records.append(record)
    write(output, {"stage": args.stage,
                   "attached_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                   "private_grades_consulted": False, "records": records})
    print(json.dumps({"status":"attached", "stage":args.stage, "records":len(records),
                      "receipt":str(output), "sha256":sha(output)}))


if __name__ == "__main__":
    main()
