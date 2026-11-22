#!/usr/bin/env python3
"""Controller-only reproducible source/reference/mutant validation; never ship to solvers."""
from __future__ import annotations
import argparse
import datetime
import difflib
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys

HERE=pathlib.Path(__file__).resolve().parent
SOURCE_MANIFEST=HERE.parents[1]/'codex_agent_tasks/source_manifest.json'
TASKS=('graph_snapshot_query','working_memory_batch')

MUTANTS={
 'graph_snapshot_query':[
  ('current_edges_only','Legacy edges are silently omitted.', 'src/mcp/wizard_db_graph.py', [('for source, memory in memories.items():','for source, memory in []:')]),
  ('legacy_wins_overlap','Legacy weight incorrectly wins overlap with the current edge table.', 'src/mcp/wizard_db_graph.py', [('edges[(edge["source_id"], edge["target_id"], edge["relationship"])] = edge["weight"]','edges.setdefault((edge["source_id"], edge["target_id"], edge["relationship"]), edge["weight"])')]),
  ('parent_local_frontier_order','Budget is applied to queue discovery order instead of globally sorted distance levels.', 'src/mcp/wizard_db_graph.py', [('ordered = sorted(distances, key=lambda mid: (distances[mid], mid))','ordered = list(distances)')]),
  ('reverse_incoming_output','Incoming traversal reverses reported edge orientation.', 'src/mcp/wizard_db_graph.py', [('"edges": [{"from": source, "to": target, "relationship": relation, "weight": weight}','"edges": [{"from": target if direction == "incoming" else source, "to": source if direction == "incoming" else target, "relationship": relation, "weight": weight}')]),
  ('omit_boundary_edges','Output contains traversal expansion edges rather than the retained induced graph.', 'src/mcp/wizard_db_graph.py', [('if source in selected and target in selected],','if source in selected and target in selected and distances[source] < depth],')]),
  ('drop_tool_options','The handler advertises options but silently drops direction and node budget.', 'src/mcp/wizard_mcp_server.py', [('direction=args.get("direction", "outgoing"), max_nodes=args.get("max_nodes", 50))','direction="outgoing", max_nodes=50)')]),
 ],
 'working_memory_batch':[
  ('prune_each_load','Ordinary rows are pruned after each insert, losing rows that a later removal would retain.', 'src/mcp/wizard_db_working_memory.py', [('            ids.append(cursor.lastrowid)\n','            ids.append(cursor.lastrowid)\n            for early in [row for row in _ordered_rows(conn, session_id) if _key_of(row) is None][7:]:\n                conn.execute("DELETE FROM working_memory WHERE id=?", (early["id"],))\n')]),
  ('wildcard_key_match','Percent and underscore are incorrectly interpreted as key wildcards.', 'src/mcp/wizard_db_working_memory.py', [('if _key_of(row) == key)', 'if _key_of(row) is not None and __import__("re").fullmatch(__import__("re").escape(key).replace("%", ".*").replace("_", "."), _key_of(row)))')]),
  ('keyed_rows_consume_capacity','Infrastructure flags wrongly compete with ordinary context for seven slots.', 'src/mcp/wizard_db_working_memory.py', [('ordinary = [row for row in _ordered_rows(conn, session_id) if _key_of(row) is None]','ordinary = _ordered_rows(conn, session_id)')]),
  ('no_id_tiebreak','Same-score, same-time rows have unstable retention and read order.', 'src/mcp/wizard_db_working_memory.py', [('ORDER BY relevance DESC, added_at DESC, id DESC','ORDER BY relevance DESC, added_at DESC')]),
  ('commit_between_operations','Each preceding operation is committed before validation of the next.', 'src/mcp/wizard_db_working_memory.py', [('        for operation in operations:\n','        for operation in operations:\n            conn.commit()\n')]),
  ('keep_newest_duplicate','Duplicate key cleanup preserves the highest ID instead of the lowest stable ID.', 'src/mcp/wizard_db_working_memory.py', [('wm_id = matches[0]','wm_id = matches[-1]'),('for duplicate in matches[1:]:','for duplicate in matches[:-1]:')]),
 ]
}

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def run_check(checker,project,output):
    process=subprocess.run([sys.executable,str(checker),'--project',str(project),'--result',str(output)],text=True,capture_output=True,timeout=60)
    output.with_suffix('.stdout.txt').write_text(process.stdout)
    output.with_suffix('.stderr.txt').write_text(process.stderr)
    report=json.loads(output.read_text())
    if process.returncode not in (0,1):raise RuntimeError(f'Unexpected checker exit {process.returncode}: {checker}')
    if (process.returncode==0)!=report['fully_passing']:raise RuntimeError('Checker exit/report disagree')
    return report

def copy_source(source,destination,manifest):
    destination.mkdir(parents=True)
    for row in manifest['files']:
        target=destination/row['path'];target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source/row['path'],target)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source');parser.add_argument('--work-root',required=True)
    parser.add_argument('--task',choices=TASKS,action='append')
    args=parser.parse_args();manifest=json.loads(SOURCE_MANIFEST.read_text())
    source=pathlib.Path(args.source or manifest['snapshot_root']).resolve();work=pathlib.Path(args.work_root).resolve()
    if work.exists():raise FileExistsError(f'Refusing existing work root: {work}')
    for row in manifest['files']:
        data=(source/row['path']).read_bytes()
        blob=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
        if len(data)!=row['expected_bytes'] or blob!=row['git_blob_sha'] or hashlib.sha256(data).hexdigest()!=row['sha256']:
            raise ValueError('Source identity mismatch: '+row['path'])
    work.mkdir(parents=True)
    for task in args.task or TASKS:
        root=HERE/task;taskwork=work/task;taskwork.mkdir()
        original=taskwork/'original';reference=taskwork/'reference'
        copy_source(source,original,manifest);copy_source(source,reference,manifest)
        subprocess.run(['git','apply',str(root/'private/reference.patch')],cwd=reference,capture_output=True,check=True)
        variants={}
        for name,project in [('original',original),('reference',reference)]:
            variants[name]={
                'public':run_check(root/'public_check.py',project,taskwork/(name+'_public.json')),
                'all':run_check(root/'private/check.py',project,taskwork/(name+'_all.json'))}
        assert variants['reference']['public']['fully_passing'] and variants['reference']['all']['fully_passing']
        assert not variants['original']['all']['fully_passing']
        expected_source={row['path'] for row in manifest['files']}
        for checked in (original,reference):
            actual_source={path.relative_to(checked).as_posix() for path in checked.rglob('*') if path.is_file()}
            assert actual_source==expected_source, (checked, actual_source-expected_source, expected_source-actual_source)
        mutation_rows=[]
        mutation_dir=root/'private/mutants';mutation_dir.mkdir(exist_ok=True)
        for name,description,path,replacements in MUTANTS[task]:
            project=taskwork/name;shutil.copytree(reference,project)
            target=project/path;before=target.read_text();after=before
            for old,new in replacements:
                assert old in after,(name,old)
                after=after.replace(old,new,1)
            target.write_text(after)
            patch=''.join(difflib.unified_diff(before.splitlines(keepends=True),after.splitlines(keepends=True),fromfile='a/'+path,tofile='b/'+path))
            patch_path=mutation_dir/(name+'.patch');patch_path.write_text(patch)
            result={'name':name,'description':description,'patch':'private/mutants/'+name+'.patch','patch_sha256':sha(patch_path),
                    'public':run_check(root/'public_check.py',project,taskwork/(name+'_public.json')),
                    'all':run_check(root/'private/check.py',project,taskwork/(name+'_all.json'))}
            if result['all']['fully_passing']:raise AssertionError('Surviving semantic mutant: '+name)
            mutation_rows.append(result)
        changed=[r['path'] for r in manifest['files'] if sha(original/r['path'])!=sha(reference/r['path'])]
        for row in manifest['files']:
            assert sha(original/row['path'])==row['sha256']
        receipt={'task_id':task,'validated_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
                 'source_repository':manifest['repository'],'source_commit':manifest['commit'],'source_file_count':len(manifest['files']),
                 'source_identity_verified':True,'checker_leaves_source_file_membership_unchanged':True,'source_mutations':[],'model_solver_pilot_performed':False,
                 'validation_mode':'ordinary Python execution of actual imported final modules and registered tool handlers; ephemeral SQLite databases',
                 'groups_total':variants['reference']['all']['groups_total'],'public_groups_total':variants['reference']['public']['groups_total'],
                 'source_changed_paths':changed,'reference_sha256':{p:sha(reference/p) for p in changed},
                 'fixture_sha256':{p:sha(root/p) for p in ('ISSUE.md','CONTRACT.md','public_check.py','manifest.json','private/check.py','private/reference.patch','private/original_manifest.json')},
                 'original':variants['original'],'reference':variants['reference'],'mutants':mutation_rows,
                 'validator_sha256':sha(pathlib.Path(__file__).resolve()),'reference_worktree':str(reference),'validation_work_root':str(taskwork)}
        (root/'private/validation.json').write_text(json.dumps(receipt,indent=2)+'\n')
        print(json.dumps({'task':task,'original':variants['original']['all']['groups_passed'],'reference':variants['reference']['all']['groups_passed'],
                          'groups':receipt['groups_total'],'killed_mutants':[r['name'] for r in mutation_rows],'private_only_kills':[r['name'] for r in mutation_rows if r['public']['fully_passing']]}))

if __name__=='__main__':main()
