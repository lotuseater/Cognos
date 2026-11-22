#!/usr/bin/env python3
"""Prepare the predeclared label-blinded sample after all final submissions."""
from __future__ import annotations
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import random
import shutil
import subprocess


def read(p):return json.loads(Path(p).read_text())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,indent=2)+'\n')


COMMON='''# Independent label-blinded patch review

Review only the assigned public bundles. Do not inspect the experiment's private
checks, references, result scores, author/solver contexts, other review bundles,
controller mapping files or unlisted directories. Do not delegate. Condition
labels and cost/correctness outcomes are intentionally withheld. This is a
supplementary review after all candidates were frozen, not a repair stage.

Each group has its complete public issue, public evidence/checker where supplied,
an original source tree, and opaque candidate source trees with unified patches.
Read the contract and relevant changed code. Candidate source is immutable;
write any small diagnostic reproducer only under your assigned work/ directory.
Do not modify original or candidate files. Ordinary source reads and focused
diagnostics are allowed. Avoid broad unrelated testing after a concrete finding
or sufficient review. The primary experiment's checker labels remain unavailable.

For every assigned candidate, report concrete findings using one of:
- demonstrated_contract_defect: a specific stated requirement fails, preferably
  with a small independently executed reproducer and exact actual/expected output;
- substantive_risk: a precise plausible reliability/maintenance risk, without
  asserting an observed contract failure;
- minor_maintainability: a localized readability/duplication concern with a reason;
- no_supported_finding: inspection found no supported issue in the reviewed scope.

Do not force an issue, use arbitrary numeric quality scores, or treat small
patches as intrinsically better. Existing unchanged behavior outside the requested
contract is not automatically a regression. Mark post-hoc diagnostic examples as
supplementary; they do not change the predeclared primary test score.

Write review.json in your review root with schema:
{reviewer, candidates:[{candidate_id, group_id, files_reviewed,
findings:[{category, file, function, explanation, requirement_basis,
reproducer_path:null_or_path, observed:null_or_value, expected:null_or_value}],
limitations}], overall_limitations}. Include every assigned candidate and at least
one category per candidate, using no_supported_finding where appropriate. Save
any diagnostic output and send the controller a short final summary. You may
infer code style, so this is label blinding rather than guaranteed total blinding.
'''


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workspace',required=True,type=Path);args=p.parse_args()
    w=args.workspace.resolve();control=w/'cognos-codex-workflow-control';m=read(control/'manifest.json')
    final=[]
    for item in m['configs'].values():
        cfg=read(item['path'])
        if cfg['stage']=='final':
            if not (Path(cfg['condition_root'])/'FINAL.json').exists():raise SystemExit('All 48 broader final candidates must be frozen')
            final.append(cfg)
    output=w/'cognos-codex-quality-review';mapping_dir=w/'cognos-codex-quality-control'
    if output.exists() or mapping_dir.exists():raise SystemExit('Refusing to overwrite a blind review')
    groups=[]
    nav=w/'cognos-codex-agent-metrics-trials';np=read(nav/'preparation_receipt.json')
    for task in ['scoped_hook_dedup','traceback_terminal_messages']:
        candidates=[]
        for condition in ['baseline','graphify','serena','contracts']:
            root=nav/condition/task
            base=next(x['local_initial_commit'] for x in np['copies'] if x['condition']==condition and x['task']==task)
            candidates.append({'condition':condition,'root':root,'base':base})
        groups.append({'study':'navigation_repeat','mechanism':'navigation','task':task,'candidates':candidates,
                       'issue':candidates[0]['root']/'_benchmark/ISSUE.md',
                       'public_check':candidates[0]['root']/'_benchmark/public_check.py'})
    for mech in sorted({c['mechanism'] for c in final}):
        cfgs=[c for c in final if c['mechanism']==mech];task=min(cfgs[0]['task_order']);candidates=[]
        for cfg in sorted(cfgs,key=lambda c:c['condition']):
            root=Path(cfg['task_paths'][task]);key=mech+'/'+cfg['condition']+'/'+task
            candidates.append({'condition':cfg['condition'],'root':root,'base':m['inputs'][key]['initial_git_commit']})
        groups.append({'study':'broader_workflows','mechanism':mech,'task':task,'candidates':candidates,
                       'issue':candidates[0]['root']/'issue.md','public_check':candidates[0]['root']/'public_check.py'})
    ids=list(range(1,25));random.Random(20261122).shuffle(ids);index=0;mapping=[];configs={}
    for reviewer in ['reviewer_a','reviewer_b']:
        root=output/reviewer;root.mkdir(parents=True);(root/'work').mkdir();(root/'COMMON.md').write_text(COMMON)
        configs[reviewer]={'reviewer':reviewer,'review_root':str(root),'groups':[]}
    for i,g in enumerate(groups):
        reviewer='reviewer_a' if i<5 else 'reviewer_b';gid=f'group_{i+1:02d}';groot=output/reviewer/gid;groot.mkdir()
        shutil.copyfile(g['issue'],groot/'issue.md');shutil.copyfile(g['public_check'],groot/'public_check.py')
        shared=g['candidates'][0]['root']/'assets'
        if shared.exists():shutil.copytree(shared,groot/'assets')
        public_candidates=[]
        # Read original source from each trial's pinned initial Git object, never references.
        for candidate in g['candidates']:
            cid=f'candidate_{ids[index]:03d}';index+=1;root=candidate['root'];dest=groot/cid;dest.mkdir()
            receipt=read(root/'_benchmark/work/receipt.json');hashes=receipt['final_source_hashes']
            for rel,h in hashes.items():
                if sha(root/rel)!=h:raise SystemExit('Source changed after freeze')
                target=dest/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/rel,target)
            tracked=set(subprocess.check_output(['git','ls-tree','-r','--name-only',candidate['base']],cwd=root,text=True).splitlines())
            patches=[];changed=[]
            for rel in sorted(hashes):
                old=subprocess.check_output(['git','show',candidate['base']+':'+rel],cwd=root) if rel in tracked else b''
                new=(root/rel).read_bytes()
                original=groot/'original'/rel;original.parent.mkdir(parents=True,exist_ok=True)
                if rel in tracked and not original.exists():original.write_bytes(old)
                if old!=new:
                    changed.append(rel);patches.extend(difflib.unified_diff(old.decode().splitlines(True),new.decode().splitlines(True),fromfile='original/'+rel,tofile=cid+'/'+rel))
            (dest/'candidate.patch').write_text(''.join(patches))
            public_candidates.append({'candidate_id':cid,'path':str(dest),'changed_production_files':changed})
            mapping.append({'candidate_id':cid,'group_id':gid,'reviewer':reviewer,'study':g['study'],
                            'mechanism':g['mechanism'],'task':g['task'],'condition':candidate['condition'],
                            'source_root':str(root),'source_hashes':hashes,'candidate_path':str(dest),
                            'patch_sha256':sha(dest/'candidate.patch')})
        # Public order has no relation to condition order.
        public_candidates.sort(key=lambda c:c['candidate_id'])
        configs[reviewer]['groups'].append({'group_id':gid,'path':str(groot),'candidates':public_candidates})
    for reviewer,cfg in configs.items():write(output/reviewer/'config.json',cfg)
    write(mapping_dir/'mapping.json',{'selection':'Alphabetically first scenario per broader mechanism; two specified navigation tasks','private_scores_consulted':False,'mapping':mapping})
    print(json.dumps({'review_groups':len(groups),'candidates':len(mapping),'reviewers':{k:len(v['groups']) for k,v in configs.items()},'mapping':str(mapping_dir/'mapping.json')}))


if __name__=='__main__':main()
