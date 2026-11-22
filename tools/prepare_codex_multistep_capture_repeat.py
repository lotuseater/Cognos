#!/usr/bin/env python3
"""Prepare an explicit instrumentation-only repeat from the ORIGINAL input tree."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import prepare_codex_multistep_trials as study


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace',required=True,type=Path)
    p.add_argument('--original',required=True)
    p.add_argument('--physical-replicate',required=True,type=int)
    p.add_argument('--reason',required=True)
    a=p.parse_args();work=a.workspace.resolve()
    manifest=study.verify_freeze(work)
    original=manifest['stages'][a.original]
    cfg=study.read(original['config'])
    receipt=study.read(Path(original['log_dir'])/'receipt.json')
    if not receipt.get('frozen'):raise ValueError('Original must be frozen and retained')
    if (work/'cognos-codex-multistep-assessment/all_candidates_frozen_before_grading.json').exists():
        raise ValueError('Refuse instrumentation selection after grading boundary')
    if any(a.original in row.get('parents',[]) for row in manifest['stages'].values()):
        raise ValueError('Already attached descendants require an explicit cascade plan')
    if a.original in manifest.get('capture_replacements',{}):
        raise ValueError('Original already has a declared replacement')
    if a.physical_replicate<=100:raise ValueError('Use a distinct physical repeat ID above100')
    addendum=study.REPO/'docs/research/codex_multistep_capture_repair_2026_11.md'
    def initial(root):
        for rel,digest in original['initial_file_hashes'].items():
            if rel in {'.gitignore','_benchmark/TASK_METADATA.json'}:continue
            content=subprocess.check_output(['git','show',original['initial_git_commit']+':'+rel],cwd=original['project'])
            if hashlib.sha256(content).hexdigest()!=digest:raise ValueError('Original prepared Git object identity mismatch: '+rel)
            path=root/rel;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content)
    replacement=study.make_stage(work,manifest,original['family'],original['scenario'],a.physical_replicate,
        original['condition'],initial,cfg['max_operations'],cfg['max_seconds'],cfg['public_check_command'],original['parents'])
    logical=a.original
    reverse={v['replacement_stage_id']:k for k,v in manifest.get('capture_replacements',{}).items()}
    while logical in reverse:logical=reverse[logical]
    manifest.setdefault('capture_replacements',{})[a.original]={
        'replacement_stage_id':replacement,'reason':a.reason,'declared_at_utc':study.now(),
        'addendum_path':str(addendum),'addendum_sha256':study.sha(addendum),
        'instrumentation_only':True,'private_results_unseen':True,
        'original_receipt_sha256':study.sha(Path(original['log_dir'])/'receipt.json'),
        'logical_replicate':manifest['stages'][logical]['replicate']}
    if original['family'] in {'note','final'}:
        links=[row for row in manifest['attachments'] if row['downstream']==a.original]
        if len(links)!=1:raise ValueError('Expected one original parent attachment')
        manifest['attachments'].append({**links[0],'downstream':replacement,'attached_at_utc':study.now()})
    study.write(study.roots(work)[0]/'manifest.json',manifest)
    print(json.dumps({'original':a.original,'replacement':replacement,'physical_stages_now':len(manifest['stages'])}))


if __name__=='__main__':main()
