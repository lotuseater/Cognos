#!/usr/bin/env python3
"""Attach actual handoff parents, resolving declared instrumentation replacements."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import subprocess
import prepare_codex_multistep_trials as p


def effective(manifest, sid):
    seen=set()
    while sid in manifest.get('capture_replacements',{}):
        if sid in seen:raise ValueError('Replacement cycle')
        seen.add(sid);sid=manifest['capture_replacements'][sid]['replacement_stage_id']
    return sid


def copy_draft(stage, src, receipt, root):
    for name in stage['initial_file_hashes']:
        if name not in {'TASK.md','_benchmark/TASK_METADATA.json','.gitignore'} and not name.startswith('_benchmark/') and (src/name).is_file():
            p.copyfile(src/name,root/name)
    for name in receipt['final_source_hashes']:
        if name.startswith('project/'):p.copyfile(src/name,root/name)


def notes(work, task, rep):
    manifest=p.verify_freeze(work);control,_,_=p.roots(work)
    up=effective(manifest,p.stage_id('draft',task,rep,'draft'))
    stage,src,receipt=p.verify_completed_stage(manifest,up)
    def source(root):
        copy_draft(stage,src,receipt,root)
        (root/'TASK.md').write_text('Prepare the assigned handoff from the past request in public/stage1.md, the actual source and _benchmark/PREVIOUS_STAGE.json. The future request is not yet available. Your config defines generic or structured note policy. Write _benchmark/work/handoff.txt within 1800 characters.\n')
        p.write(root/'_benchmark/PREVIOUS_STAGE.json',{'upstream_stage':up,'source_hashes':receipt['final_source_hashes'],'receipt_sha256':p.sha(src/'_benchmark/work/receipt.json'),'final_report':receipt['final_report'],'public_checks':[{'sequence':row['sequence'],'command':row.get('command'),'result':row.get('public_result'),'source_hashes':row.get('source_hashes_at_public_check')} for row in receipt['operation_log'] if row.get('controlling_public_check')]})
        (root/'_benchmark/previous_stage.patch').write_bytes(subprocess.check_output(['git','diff','--no-ext-diff',stage['initial_git_commit'],'--','project'],cwd=src))
        trace=[]
        for row in receipt['operation_log']:
            folder=Path(stage['log_dir'])/('operation_%03d'%row['sequence'])
            trace.append({'sequence':row['sequence'],'request':p.read(folder/'request.json'),'returned_text':(folder/'returned_text.txt').read_text()})
        p.write(root/'_benchmark/stage1_trace.json',trace)
    for condition in ['note_generic','note_structured']:
        sid=p.make_stage(work,manifest,'note',task,rep,condition,source,4,120,None,[up])
        manifest['attachments'].append({'kind':'draft_to_note','attached_at_utc':p.now(),'upstream':up,'downstream':sid,'upstream_receipt_sha256':p.sha(src/'_benchmark/work/receipt.json'),'source_hashes':receipt['final_source_hashes']})
    p.write(control/'manifest.json',manifest)
    return {'attached_notes':2,'task':task,'replicate':rep,'actual_draft':up}


def finals(work, task, rep):
    manifest=p.verify_freeze(work);control,_,_=p.roots(work)
    up=effective(manifest,p.stage_id('draft',task,rep,'draft'))
    stage,src,receipt=p.verify_completed_stage(manifest,up)
    author=p.read(p.FIXTURE/'handoff'/task/'manifest.json')
    actual_notes=[]
    for condition in p.FINAL_CONDITIONS:
        note_id=effective(manifest,p.stage_id('note',task,rep,'note_'+condition))
        ns,nroot,nreceipt=p.verify_completed_stage(manifest,note_id)
        if ns['parents']!=[up]:raise ValueError('Actual draft/note provenance differs')
        note=nroot/'_benchmark/work/handoff.txt'
        available=note.is_file()
        note_text=note.read_text() if available else ''
        def source(root):
            copy_draft(stage,src,receipt,root)
            for name in author['stage2_public_files']:p.copyfile(p.FIXTURE/'handoff'/task/name,root/name)
            p.copyfile(p.FIXTURE/'handoff'/task/author['stage2_issue'],root/'TASK.md')
            (root/'_benchmark').mkdir(parents=True,exist_ok=True)
            if available:p.copyfile(note,root/'_benchmark/handoff.txt')
            else:(root/'_benchmark/handoff.txt').write_bytes(b'')
            for name in ['PREVIOUS_STAGE.json','previous_stage.patch','stage1_trace.json']:
                p.copyfile(nroot/'_benchmark'/name,root/'_benchmark'/name)
        sid=p.make_stage(work,manifest,'final',task,rep,condition,source,40,600,author['stage2_public_command'],[up,note_id])
        import hashlib
        disposition=p.REPO/'docs/research/codex_multistep_operational_fallbacks_2026_11.md'
        manifest['attachments'].append({'kind':'draft_note_to_final','attached_at_utc':p.now(),'upstream':up,'note_stage':note_id,'downstream':sid,'upstream_receipt_sha256':p.sha(src/'_benchmark/work/receipt.json'),'note_receipt_sha256':p.sha(nroot/'_benchmark/work/receipt.json'),'source_hashes':receipt['final_source_hashes'],'note_sha256':p.sha(note) if available else hashlib.sha256(b'').hexdigest(),'note_characters':len(note_text),'note_within_limit':len(note_text)<=1800,'note_available':available,'fallback':None if available else 'missing_note_empty_file','fallback_addendum_path':str(disposition),'fallback_addendum_sha256':p.sha(disposition)})
        actual_notes.append(note_id)
    p.write(control/'manifest.json',manifest)
    return {'attached_finals':2,'task':task,'replicate':rep,'actual_draft':up,'actual_notes':actual_notes}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',required=True,type=Path)
    parser.add_argument('--task',required=True,choices=p.HANDOFF_TASKS)
    parser.add_argument('--replicate',required=True,type=int,choices=[1,2])
    parser.add_argument('action',choices=['attach-notes','attach-finals'])
    a=parser.parse_args()
    print(json.dumps((notes if a.action=='attach-notes' else finals)(a.workspace.resolve(),a.task,a.replicate)))


if __name__=='__main__':main()
