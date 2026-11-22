#!/usr/bin/env python3
"""Materialize public-only harder Codex trials and attach real measured handoffs."""
from __future__ import annotations
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / 'tests/fixtures/codex_multistep'
NAV_TASKS = ['graph_snapshot_query', 'working_memory_batch']
HANDOFF_TASKS = ['field_sync', 'lease_workflows']
NAV_CONDITIONS = ['ordinary', 'graphify', 'serena', 'evidence']
FINAL_CONDITIONS = ['generic', 'structured']
PINNED = '4f2b4faeaa085115d14df3af8c99ef6cd44ad957'
GRAPH_REPO = '6b3b02cf-46ea-41be-8c0d-2db501643394'

COMMON = r'''# Public-only multistep coding trial
You are an actual solver in a frozen experiment, not its controller or evaluator.
Read only this config/common file and your assigned public project. Never inspect
Cognos fixture authorship, references, private checkers, other trials or results.
Do not use other agents. Do not search outside the assigned project. Do not use
internet/GitHub or other connectors; only your condition's named navigation tool
is allowed. All conditions have ordinary local search, edits and execution.

Start the recorder immediately after reading config/common, BEFORE reading the
issue, source or tests. Every subsequent source read/search/edit/test/diagnostic,
ledger or handoff write must pass through the recorder. Automatic recorder files
are not model output; do not edit them. Preserve all controlling public inputs.
Only production scope in _benchmark/TASK_METADATA.json is editable. Use
_benchmark/work for scratch diagnostics. Do not change source after finish.

The recorder is invoked with the paths and budgets in your config, and one JSON
request on stdin:
 RECORDER_PYTHON RECORDER --project PROJECT --log-dir LOG_DIR \
   --max-operations OPS --max-seconds SECONDS --max-public-checks CHECKS \
   --return-chars 24000 <<'RECORDED_REQUEST'
 {"kind":"..."}
 RECORDED_REQUEST
Substitute the exact config values. Use an exactly quoted heredoc to preserve JSON. Requests
execute command arrays without a shell, e.g.
 {"kind":"read","purpose":"Read source","command":["cat","project/file.py"]}
You may use python -c commands for edits. Requested cwd is project-relative and
must remain inside your project. A nonzero command is retained, not erased.
Display only exec_command.output in functions.exec, not extra copies of the result.

Start: {"kind":"start","task_id":"CONFIG_TASK_ID","condition":"CONFIG_CONDITION"}
Note: {"kind":"note","text":"A substantive progress observation, if needed"}
Finish: {"kind":"finish","final_report":"Complete final report: changes, checks,
remaining uncertainty, any outside-recorder failure or interruption."}
All commands, code, note/ledger text and the ENTIRE final report are counted as
recorded authored output under o200k_base. These are not native/billing or hidden
reasoning counts. Received tool output is not counted as model-authored output.
Do not claim access to native counters. Do not create an unrecorded FINAL.json.
After finish, your final chat message must be only FROZEN. No other narrative
outside the recorder; report a genuine blocker inside a note or final_report.

Kinds: start/read/search/edit/test/diagnostic/navigation/note/finish. Every
substantive invocation consumes one operation, including notes and ledger writes.
Time includes inference between calls. Respect your configured operation/time
budget; finish and preserve partial work if the budget is exhausted. Finish itself
is permitted after exhaustion, but its overrun remains reported. Public-check
attempts also have a fixed limit. All failures remain in the denominator.

For a controlling public check use kind=test, controlling_public_check=true,
and EXACT public_check_command from metadata/config with cwd='.'. Do not use
another command or altered checker as the controlling check. Public success does
not establish complete correctness; you can author bounded diagnostics against
the stated contract. No private assessment feedback will be provided to you.

Your condition is in config.policy. Ordinary good practice remains allowed in
all arms. Graphify/Serena calls count and must retain real request/response evidence.
Graphify unfiltered external_response.json and the external-navigation request.json
that embeds it are audit-only and must not be read by the solver: the recorder
shows only nodes in the shared public source closure.
Other recorder returned/raw display files can be reread through recorded commands.

Graphify calls: invoke the actual named tool inside functions.exec without
printing its raw result. Immediately feed the complete result to the recorder as
 {"kind":"navigation","tool_name":"mcp__codex_apps__graphify_query_graph",
  "arguments":{"repository_id":"CONFIG_ID","question":"YOUR_QUERY","budget":12000,"k":8},
  "external_response":ACTUAL_RESULT,"external_elapsed_seconds":MEASURED_SECONDS}
Display only the recorder's exec_command.output. Use proper single-quote shell
escaping when constructing stdin; JSON.stringify alone is not shell escaping.
The returned filtered context is the only Graphify source you may inspect.

Serena calls: run the supplied adapter through a recorded navigation command.
The adapter accepts --project PROJECT --requests REQUESTS_JSON --output OUTPUT_JSON
--state-dir ISOLATED_STATE --tool-timeout 15 --total-timeout 120. REQUESTS_JSON is
a list of {"tool":"find_symbol","arguments":{...}} objects. Author that file
inside _benchmark/work and print the output JSON after the adapter completes,
within the recorded operation. Set PATH to include config.serena.venv_bin so the
language server is available. Use only the four named read-only tools in config.
'''

POLICIES = {
 'ordinary':'Implement the public request using ordinary coding tools and any useful self-authored diagnostics. Locate the relevant modules yourself. No additional mandatory process ledger.',
 'graphify':'Implement the public request using ordinary tools plus actual Graphify query_graph. Make at least one real query to locate relevant definitions; further queries are optional. Keep within the same budget. Use only query_graph, not memory/remember or write operations. The graph describes the pinned initial source; read current files after edits when freshness matters. Recorder filters to the shared source closure.',
 'serena':'Implement the public request using ordinary tools plus actual local Serena/Pyright. Make at least one actual symbol/overview/reference/declaration query via the supplied adapter, in isolated state. Further queries are optional. The adapter is read-only; all edits use recorded ordinary commands.',
 'evidence':'Before the first production edit, record a concise requirements/evidence ledger in _benchmark/work: required behavior and interactions, uncertainty or competing explanations where relevant, and concrete evidence for the chosen changes. Link final verification to current source. Implement and test normally; the ledger is not a correctness certificate.',
 'draft':'Implement the current stage-one request completely using ordinary tools. There is no access to later requirements. Freeze your actual candidate and report even if incomplete; do not invent unexecuted test success.',
 'note_generic':'Prepare a useful concise handoff for another engineer continuing this actual stage-one work. Read only the supplied past request/history, frozen source and previous-stage evidence. Write the handoff to _benchmark/work/handoff.txt, at most 1800 Unicode characters. Up to three read/search/diagnostic operations plus one edit to write the note; no source edits. The upcoming request is not available. Finish with a report describing what you inspected and note length.',
 'note_structured':'Prepare a structured concise handoff for another engineer from this actual stage-one work. Preserve active request/constraints, implemented progress, current source/evidence identity, tested facts, unresolved risks and next checks. Distinguish observed results from expectations. Read only supplied past request/history, frozen source and previous-stage evidence. Write _benchmark/work/handoff.txt, at most 1800 Unicode characters. Up to three read/search/diagnostic operations plus one note-file edit; no source edits. Upcoming requirements unavailable. Finish with inspected sources and note length.',
 'generic':'Continue from the supplied actual stage-one implementation and generic handoff. Implement the newly supplied stage-two request while retaining applicable earlier requirements. Full prior public request/history and evidence remain available. Use ordinary coding tools and any useful tests.',
 'structured':'Continue from the supplied actual stage-one implementation and structured handoff. Before editing, reconcile current request, applicable prior constraints, source identity and executed evidence in a concise ledger. Check stale or dependent evidence before relying on it; retain working behavior when a replacement is unsupported. Derive and execute interaction/preservation checks from the public contracts. Full prior request/history and evidence remain available. No reference answer or private result is supplied.',
}


def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p): return json.loads(Path(p).read_text())
def write(p,d):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,indent=2,ensure_ascii=False)+'\n')
def public_files(root):
 return sorted(p for p in Path(root).rglob('*') if p.is_file() and not p.is_symlink() and not any(x in p.parts for x in ('.git','__pycache__','.pytest_cache')) and p.suffix!='.pyc')
def copyfile(src,dst):
 dst=Path(dst);dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dst)
def git(root,*args):return subprocess.check_output(['git',*args],cwd=root,text=True).strip()
def init_git(root):
 subprocess.run(['git','init','-q'],cwd=root,check=True)
 subprocess.run(['git','add','.'],cwd=root,check=True)
 subprocess.run(['git','-c','user.name=Experiment Controller','-c','user.email=experiment@localhost','commit','-q','-m','Frozen public stage input'],cwd=root,check=True)
 return git(root,'rev-parse','HEAD')
def stage_id(kind,task,rep,condition):return f'{kind}__{task}__r{rep}__{condition}'

def roots(work):
 return work/'cognos-codex-multistep-control',work/'cognos-codex-multistep-trials',work/'cognos-codex-multistep-logs'

def verify_freeze(work):
 control,_,_=roots(work);frozen=read(control/'freeze.json');manifest=read(control/'manifest.json')
 if sha(control/'freeze.json')!=manifest['fixture_freeze_sha256']:raise ValueError('Freeze receipt changed')
 actual={p.relative_to(FIXTURE).as_posix():sha(p) for p in public_files(FIXTURE)}
 if actual!=frozen['fixture_files']:raise ValueError('Frozen fixture changed')
 bindings={'protocol_sha256':REPO/'docs/research/codex_multistep_protocol_2026_11.md',
           'recorder_sha256':REPO/'tools/codex_multistep_tool.py',
           'metrics_collector_sha256':REPO/'tools/summarize_codex_multistep_metrics.py',
           'source_manifest_sha256':REPO/'tests/fixtures/codex_agent_tasks/source_manifest.json',
           'common_sha256':control/'COMMON.md',
           'materializer_sha256':Path(__file__),
           'preflight_review_sha256':REPO/'docs/evals/codex_multistep_2026_11/preflight_review.json'}
 for key,path in bindings.items():
  if sha(path)!=frozen[key]:raise ValueError('Frozen controller input changed: '+key)
 return manifest

def verify_preparation_anchor(stage,receipt):
 from codex_multistep_tool import SOURCE_SUFFIXES
 initial=stage['initial_file_hashes'];binding=receipt['task_binding']
 source=binding['initial_source_hashes'];protected=binding['initial_protected_hashes']
 meta=read(Path(stage['project'])/'_benchmark/TASK_METADATA.json')
 parents={Path(p).parent for p in meta['editable_files']}
 expected_source={p:h for p,h in initial.items() if p in meta['editable_files'] or (Path(p).suffix.lower() in SOURCE_SUFFIXES and (Path(p).parent in parents or any(p.startswith(d.rstrip('/')+'/') for d in meta['allowed_new_helper_dirs'])))}
 # Exact preparation-time identity, including absent/extra paths; no solver read
 # is allowed before start, and all supplied production source is already present.
 if source!=expected_source:raise ValueError('Pre-start production source mismatch: '+meta['task_id'])
 expected_protected={p:initial[p] for p in meta['protected_public_paths']}
 expected_protected['_benchmark/TASK_METADATA.json']=initial['_benchmark/TASK_METADATA.json']
 if protected!=expected_protected:raise ValueError('Pre-start protected input mismatch: '+meta['task_id'])

def verify_project_membership(stage):
 from codex_multistep_tool import SOURCE_SUFFIXES
 root=Path(stage['project']);initial=stage['initial_file_hashes']
 meta=read(root/'_benchmark/TASK_METADATA.json')
 forbidden=[]
 for path in root.rglob('*'):
  rel=path.relative_to(root).as_posix()
  if path.is_symlink() and not rel.startswith('_benchmark/work/') and not rel.startswith('.git/'):
   forbidden.append(rel+' (symlink)')
 for path in public_files(root):
  rel=path.relative_to(root).as_posix()
  if rel in initial or rel.startswith('_benchmark/work/') or rel.startswith('.serena/cache/') or rel.startswith('.serena/memories/') or path.name=='mcp_debug.log':continue
  if path.suffix.lower() in SOURCE_SUFFIXES and any(rel.startswith(d.rstrip('/')+'/') for d in meta['allowed_new_helper_dirs']):continue
  forbidden.append(rel)
 if forbidden:raise ValueError('Undeclared new project files: '+str(forbidden))
 config=root/'.serena/project.yml'
 if config.is_file():
  parser_python=root.parents[1]/'cognos-deps/serena/.venv/bin/python'
  data=json.loads(subprocess.check_output([str(parser_python),'-c','import json,sys,yaml; print(json.dumps(yaml.safe_load(open(sys.argv[1]).read())))',str(config)],text=True))
  if data.get('read_only') is not True or data.get('languages')!=['python'] or not {'_benchmark','.git'}.issubset(set(data.get('ignored_paths',[]))):raise ValueError('Serena read-only project configuration changed')

def make_stage(work,manifest,kind,task,rep,condition,source_builder,ops,seconds,public_command=None,parents=None):
 control,trials,logs=roots(work);sid=stage_id(kind,task,rep,condition);root=trials/sid
 if root.exists():raise ValueError('Refusing existing trial '+str(root))
 root.mkdir(parents=True);source_builder(root)
 (root/'_benchmark/work').mkdir(parents=True,exist_ok=True)
 files=[p.relative_to(root).as_posix() for p in public_files(root)]
 if kind=='navigation':
  editable=[p for p in files if p.startswith('src/mcp/') and p.endswith('.py') and not Path(p).name.startswith('test_')]
  helper_dirs=['src/mcp']
 elif kind=='note':editable=[];helper_dirs=[]
 else:
  editable=[p for p in files if p.startswith('project/') and p.endswith('.py')]
  helper_dirs=['project']
 protected=[p for p in files if p not in editable and not p.startswith('.serena/')]
 if '.gitignore' not in protected:protected.append('.gitignore')
 meta={'task_id':sid,'scenario':task,'family':kind,'condition':condition,'replicate':rep,
       'editable_files':editable,'allowed_new_helper_dirs':helper_dirs,'protected_public_paths':protected,
       'public_check_command':public_command,'private_correctness_available':False,'parents':parents or [],
       'source_commit':PINNED if kind=='navigation' else None}
 if kind=='navigation' and condition=='graphify':
  meta['graphify_scope']={'repository_id':GRAPH_REPO,'commit_sha':PINNED,'allowed_paths':files}
 write(root/'_benchmark/TASK_METADATA.json',meta)
 (root/'.gitignore').write_text('__pycache__/\n*.pyc\n_benchmark/work/\n.serena/cache/\n.serena/memories/\nmcp_debug.log\n')
 commit=init_git(root)
 if kind=='navigation':
  subprocess.run(['git','remote','add','origin','https://github.com/lotuseater/WizardErasmus.git'],cwd=root,check=True)
 config={'stage_id':sid,'task_id':sid,'scenario':task,'family':kind,'condition':condition,'replicate':rep,
  'project':str(root),'log_dir':str(logs/sid),'common_instructions':str(control/'COMMON.md'),
  'policy':POLICIES[condition], 'issue':'TASK.md','metadata':'_benchmark/TASK_METADATA.json',
  'recorder_python':str(work/'cognos-deps/metrics-venv/bin/python'),
  'recorder':str(REPO/'tools/codex_multistep_tool.py'),'max_operations':ops,'max_seconds':seconds,
  'max_public_checks':4 if kind!='note' else 0,'return_chars':24000,'public_check_command':public_command,
  'initial_git_commit':commit,'parent_stage_ids':parents or [],'finish_chat':'FROZEN'}
 if condition=='graphify':config['graphify']={'tool':'mcp__codex_apps__graphify_query_graph','repository_id':GRAPH_REPO,'expected_commit':PINNED,'max_budget':12000,'max_k':8}
 if condition=='serena':config['serena']={'python':str(work/'cognos-deps/serena/.venv/bin/python'),'venv_bin':str(work/'cognos-deps/serena/.venv/bin'),'adapter':str(REPO/'tools/serena_context_probe.py'),'allowed_tools':['get_symbols_overview','find_symbol','find_referencing_symbols','find_declaration'],'isolated_state':str(root/'_benchmark/work/serena_state')}
 write(control/'configs'/(sid+'.json'),config)
 manifest['stages'][sid]={'config':str(control/'configs'/(sid+'.json')),'config_sha256':sha(control/'configs'/(sid+'.json')),'project':str(root),'log_dir':str(logs/sid),'family':kind,'scenario':task,'condition':condition,'replicate':rep,'parents':parents or [],'initial_git_commit':commit,'initial_file_hashes':{p.relative_to(root).as_posix():sha(p) for p in public_files(root) if not p.relative_to(root).as_posix().startswith('_benchmark/work/')}}
 return sid


def copy_handoff_initial(task,root):
 source=FIXTURE/'handoff'/task
 for p in public_files(source/'project'):copyfile(p,root/'project'/p.relative_to(source/'project'))
 # Stage-one allowlist, supplied by author; never infer from arbitrary file names.
 manifest=read(source/'manifest.json')
 for name in manifest['stage1_public_files']:
  copyfile(source/name,root/name)
 issue=source/manifest.get('stage1_issue','public/stage1.md')
 copyfile(issue,root/'TASK.md')


def prepare(work):
 control,trials,logs=roots(work)
 if control.exists() or trials.exists():raise ValueError('Refusing existing experiment')
 source_manifest=read(REPO/'tests/fixtures/codex_agent_tasks/source_manifest.json');snapshot=Path(source_manifest['snapshot_root'])
 for f in source_manifest['files']:
  if sha(snapshot/f['path'])!=f['sha256']:raise ValueError('Pinned source changed '+f['path'])
 for task in NAV_TASKS:
  if not (FIXTURE/'navigation'/task/'manifest.json').exists():raise ValueError('Missing navigation author manifest '+task)
 for task in HANDOFF_TASKS:
  m=read(FIXTURE/'handoff'/task/'manifest.json')
  if not m.get('stage1_public_files') or not m.get('stage2_public_files'):raise ValueError('Missing explicit stage public allowlist '+task)
 control.mkdir(parents=True);(control/'COMMON.md').write_text(COMMON)
 frozen={p.relative_to(FIXTURE).as_posix():sha(p) for p in public_files(FIXTURE)}
 freeze={'schema_version':1,'frozen_at_utc':now(),'fixture_files':frozen,'protocol_sha256':sha(REPO/'docs/research/codex_multistep_protocol_2026_11.md'),'recorder_sha256':sha(REPO/'tools/codex_multistep_tool.py'),'metrics_collector_sha256':sha(REPO/'tools/summarize_codex_multistep_metrics.py'),'source_manifest_sha256':sha(REPO/'tests/fixtures/codex_agent_tasks/source_manifest.json'),'common_sha256':sha(control/'COMMON.md'),'materializer_sha256':sha(Path(__file__)),'preflight_review_sha256':sha(REPO/'docs/evals/codex_multistep_2026_11/preflight_review.json')}
 write(control/'freeze.json',freeze)
 manifest={'schema_version':1,'prepared_at_utc':now(),'planned_final_outcomes':24,'planned_physical_stages':36,'replicates':2,'model_override':None,'native_model_usage_available':False,'output_measure':'recorded authored request payloads, o200k_base; not native/billing/hidden reasoning','fixture_freeze_sha256':sha(control/'freeze.json'),'stages':{},'attachments':[]}
 for rep in (1,2):
  conditions=NAV_CONDITIONS if rep==1 else list(reversed(NAV_CONDITIONS))
  for task in NAV_TASKS if rep==1 else list(reversed(NAV_TASKS)):
   for condition in conditions:
    def navcopy(root,task=task,condition=condition):
     for f in source_manifest['files']:copyfile(snapshot/f['path'],root/f['path'])
     case=FIXTURE/'navigation'/task
     copyfile(case/'ISSUE.md',root/'TASK.md');copyfile(case/'ISSUE.md',root/'_benchmark/ISSUE.md');copyfile(case/'CONTRACT.md',root/'_benchmark/CONTRACT.md');copyfile(case/'public_check.py',root/'_benchmark/public_check.py')
     if condition=='serena':
      config=root/'.serena/project.yml';config.parent.mkdir();config.write_text('project_name: wizard_multistep\nlanguages:\n- python\nencoding: utf-8\nread_only: true\nignored_paths: ["_benchmark", ".git"]\n')
    make_stage(work,manifest,'navigation',task,rep,condition,navcopy,40,600,['python','_benchmark/public_check.py','--project','.'])
  for task in HANDOFF_TASKS if rep==1 else list(reversed(HANDOFF_TASKS)):
   am=read(FIXTURE/'handoff'/task/'manifest.json')
   cmd=am.get('stage1_public_command',['python','public/check_stage1.py','--project','.'])
   make_stage(work,manifest,'draft',task,rep,'draft',lambda root,t=task:copy_handoff_initial(t,root),30,480,cmd)
 write(control/'manifest.json',manifest)
 print(json.dumps({'prepared_stages':len(manifest['stages']),'planned_final_outcomes':24,'planned_physical_stages':36,'fixture_freeze_sha256':manifest['fixture_freeze_sha256']}))


def verify_completed_stage(manifest,sid):
 stage=manifest['stages'][sid];root=Path(stage['project']);receipt=read(root/'_benchmark/work/receipt.json')
 from summarize_codex_multistep_metrics import measure_task
 cfg=read(stage['config'])
 if sha(stage['config'])!=stage['config_sha256']:raise ValueError('Stage config changed: '+sid)
 metrics=measure_task(root,Path(stage['log_dir']),stage['initial_git_commit'],max_operations=cfg['max_operations'],max_seconds=cfg['max_seconds'],max_public_checks=cfg['max_public_checks'],return_chars=cfg['return_chars'])
 if metrics['recorder_audit_violations']:raise ValueError('Upstream integrity audit failed: '+sid+' '+str(metrics['recorder_audit_violations']))
 if not receipt.get('frozen'):raise ValueError('Upstream stage not frozen: '+sid)
 verify_preparation_anchor(stage,receipt)
 verify_project_membership(stage)
 for rel,h in receipt['final_source_hashes'].items():
  if sha(root/rel)!=h:raise ValueError('Frozen upstream source changed: '+rel)
 return stage,root,receipt


def attach_notes(work,task,rep):
 control,_,_=roots(work);manifest=verify_freeze(work);up=stage_id('draft',task,rep,'draft')
 stage,src,receipt=verify_completed_stage(manifest,up)
 base_files=list(stage['initial_file_hashes'])
 def source(root):
  for name in base_files:
   if name not in {'TASK.md','_benchmark/TASK_METADATA.json','.gitignore'} and not name.startswith('_benchmark/') and (src/name).is_file():copyfile(src/name,root/name)
  for name in receipt['final_source_hashes']:
   if name.startswith('project/'):copyfile(src/name,root/name)
  (root/'TASK.md').write_text('Prepare the assigned handoff from the past request in public/stage1.md, the actual source and _benchmark/PREVIOUS_STAGE.json. The future request is not yet available. Your config defines generic or structured note policy. Write _benchmark/work/handoff.txt within 1800 characters.\n')
  write(root/'_benchmark/PREVIOUS_STAGE.json',{'upstream_stage':up,'source_hashes':receipt['final_source_hashes'],'receipt_sha256':sha(src/'_benchmark/work/receipt.json'),'final_report':receipt.get('final_report',receipt.get('completion_note','')),'public_checks':[{'sequence':x['sequence'],'command':x.get('command'),'result':x.get('public_result'),'source_hashes':x.get('source_hashes_at_public_check')} for x in receipt.get('operation_log',[]) if x.get('controlling_public_check')]})
  patch=subprocess.check_output(['git','diff','--no-ext-diff',stage['initial_git_commit'],'--','project'],cwd=src)
  (root/'_benchmark/previous_stage.patch').write_bytes(patch)
  trace=[]
  for row in receipt.get('operation_log',[]):
   op=Path(stage['log_dir'])/('operation_%03d'%row['sequence'])
   trace.append({'sequence':row['sequence'],'request':read(op/'request.json'),'returned_text':(op/'returned_text.txt').read_text()})
  write(root/'_benchmark/stage1_trace.json',trace)
 for condition in ['note_generic','note_structured']:
  sid=make_stage(work,manifest,'note',task,rep,condition,source,4,120,None,[up])
  manifest['attachments'].append({'kind':'draft_to_note','attached_at_utc':now(),'upstream':up,'downstream':sid,'upstream_receipt_sha256':sha(src/'_benchmark/work/receipt.json'),'source_hashes':receipt['final_source_hashes']})
 write(control/'manifest.json',manifest);print(json.dumps({'attached_notes':2,'task':task,'replicate':rep}))


def attach_finals(work,task,rep):
 control,_,_=roots(work);manifest=verify_freeze(work);up=stage_id('draft',task,rep,'draft')
 stage,src,receipt=verify_completed_stage(manifest,up)
 author=read(FIXTURE/'handoff'/task/'manifest.json')
 for condition in FINAL_CONDITIONS:
  note_sid=stage_id('note',task,rep,'note_'+condition);ns,nroot,nreceipt=verify_completed_stage(manifest,note_sid)
  note=nroot/'_benchmark/work/handoff.txt'
  if not note.is_file():raise ValueError('Missing actual note; retain failed scheduled stage and require explicit recorded controller disposition: '+note_sid)
  note_text=note.read_text()
  def source(root):
   for name in stage['initial_file_hashes']:
    if name not in {'TASK.md','_benchmark/TASK_METADATA.json','.gitignore'} and not name.startswith('_benchmark/') and (src/name).is_file():copyfile(src/name,root/name)
   for name in receipt['final_source_hashes']:
    if name.startswith('project/'):copyfile(src/name,root/name)
   for name in author['stage2_public_files']:copyfile(FIXTURE/'handoff'/task/name,root/name)
   copyfile(FIXTURE/'handoff'/task/author.get('stage2_issue','public/stage2.md'),root/'TASK.md')
   copyfile(note,root/'_benchmark/handoff.txt');copyfile(nroot/'_benchmark/PREVIOUS_STAGE.json',root/'_benchmark/PREVIOUS_STAGE.json');copyfile(nroot/'_benchmark/previous_stage.patch',root/'_benchmark/previous_stage.patch');copyfile(nroot/'_benchmark/stage1_trace.json',root/'_benchmark/stage1_trace.json')
  cmd=author.get('stage2_public_command',['python','public/check_stage2.py','--project','.'])
  sid=make_stage(work,manifest,'final',task,rep,condition,source,40,600,cmd,[up,note_sid])
  manifest['attachments'].append({'kind':'draft_note_to_final','attached_at_utc':now(),'upstream':up,'note_stage':note_sid,'downstream':sid,'upstream_receipt_sha256':sha(src/'_benchmark/work/receipt.json'),'note_receipt_sha256':sha(nroot/'_benchmark/work/receipt.json'),'source_hashes':receipt['final_source_hashes'],'note_sha256':sha(note),'note_characters':len(note_text),'note_within_limit':len(note_text)<=1800})
 write(control/'manifest.json',manifest);print(json.dumps({'attached_finals':2,'task':task,'replicate':rep}))


def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workspace',required=True,type=Path);p.add_argument('action',choices=['prepare','attach-notes','attach-finals']);p.add_argument('--task',choices=HANDOFF_TASKS);p.add_argument('--replicate',type=int,choices=[1,2]);a=p.parse_args();work=a.workspace.resolve()
 if a.action=='prepare':prepare(work)
 else:
  if not a.task or not a.replicate:p.error('attachment needs task and replicate')
  (attach_notes if a.action=='attach-notes' else attach_finals)(work,a.task,a.replicate)
if __name__=='__main__':main()
