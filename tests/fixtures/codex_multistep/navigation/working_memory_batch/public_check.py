from __future__ import annotations
import argparse
import copy
import importlib
import json
import math
import os
import pathlib
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

PROJECT = pathlib.Path('.')

class ProjectCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='wizard_multistep_')
        self.addCleanup(self.temp.cleanup)
        self.base = pathlib.Path(self.temp.name)
        self.db_path = self.base / 'state.sqlite'
        environment = mock.patch.dict(os.environ, {'WIZARD_DB':str(self.db_path), 'WIZARD_INSTANCE_DB_DIR':str(self.base / 'instances')})
        environment.start()
        self.addCleanup(environment.stop)
        sys.dont_write_bytecode = True
        mcp = PROJECT / 'src' / 'mcp'
        if str(mcp) not in sys.path:
            sys.path.insert(0, str(mcp))
        self.db = importlib.import_module('wizard_db')
        self.db.DEFAULT_DB_PATH = str(self.db_path)
        self.db._sqlite_vec_available = False
        self.db.init_db()
        original_open = open
        def quiet_log(path, *args, **kwargs):
            if isinstance(path, (str, pathlib.Path)) and str(path).endswith('/mcp_debug.log'):
                path = self.base / 'server.log'
            return original_open(path, *args, **kwargs)
        with mock.patch('builtins.open', quiet_log):
            self.server = importlib.import_module('wizard_mcp_server')
        self.server._DEBUG_LOG = str(self.base / 'server.log')
        self.server._db = self.db
        self.invalidations = []
        def invalidate():
            self.invalidations.append(True)
            return {'deleted': 3, 'cache_available': True}
        self.cache_patch = mock.patch.object(self.server, '_invalidate_current_project_memory_cache', invalidate)
        self.cache_patch.start()
        self.addCleanup(self.cache_patch.stop)

    def memory(self, mid, *, links=None, title=None, content=None):
        with self.db.get_db() as conn:
            conn.execute('INSERT INTO structured_memory (id,memory_type,title,content,category,confidence,project_scope,related_ids,created_at) VALUES (?,?,?,?,?,?,?,?,?)',
                         (mid, 'semantic', title or f'node-{mid}', content or f'content-{mid}', 'test', 0.8, 'fixture', json.dumps(links) if links is not None else None, 123))
        return mid

    def edge(self, source, target, relation='related', weight=1.0):
        with self.db.get_db() as conn:
            conn.execute('INSERT INTO memory_edges (source_id,target_id,relationship,weight,created_at,last_activated) VALUES (?,?,?,?,?,?)', (source,target,relation,weight,101,102))

    def raw_wm(self, session, content, relevance=1.0, added_at=1, memory_id=None):
        with self.db.get_db() as conn:
            cursor = conn.execute('INSERT INTO working_memory (session_id,memory_id,content,relevance,added_at) VALUES (?,?,?,?,?)', (session,memory_id,content,relevance,added_at))
            return cursor.lastrowid

    def dispatch(self, name, args):
        matches = [tool for tool in self.server.TOOLS if tool['name'] == name]
        self.assertEqual(len(matches), 1, f'Expected one registered {name} tool')
        return matches[0]['handler'](args)

    def snapshot(self):
        with self.db.get_db() as conn:
            return {name: [tuple(row) for row in conn.execute(f'SELECT * FROM {name} ORDER BY id').fetchall()]
                    for name in ('structured_memory','memory_edges','working_memory')}

    def assert_error(self, value):
        self.assertEqual(value.get('status'), 'error')
        self.assertIsInstance(value.get('error'), str)
        self.assertTrue(value['error'])

class GroupResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.groups = []
    def addSuccess(self, test):
        super().addSuccess(test); self.groups.append({'id': test._testMethodName.split('_')[1], 'name': test._testMethodName, 'passed': True})
    def addFailure(self, test, err):
        super().addFailure(test, err); self.groups.append({'id': test._testMethodName.split('_')[1], 'name': test._testMethodName, 'passed': False, 'kind': 'failure'})
    def addError(self, test, err):
        super().addError(test, err); self.groups.append({'id': test._testMethodName.split('_')[1], 'name': test._testMethodName, 'passed': False, 'kind': 'error'})

def run(case, argv=None):
    global PROJECT
    parser = argparse.ArgumentParser()
    parser.add_argument('--project', required=True)
    parser.add_argument('--result')
    args = parser.parse_args(argv)
    PROJECT = pathlib.Path(args.project).resolve()
    if hasattr(case, '_support_module'):
        case._support_module.PROJECT = PROJECT
    result = unittest.TextTestRunner(verbosity=1, resultclass=GroupResult).run(unittest.defaultTestLoader.loadTestsFromTestCase(case))
    report = {'task_id': TASK_ID, 'groups_total': result.testsRun, 'groups_passed': sum(row['passed'] for row in result.groups), 'fully_passing': result.wasSuccessful(), 'groups': sorted(result.groups, key=lambda row: row['id'])}
    if args.result:
        pathlib.Path(args.result).write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, sort_keys=True))
    return 0 if result.wasSuccessful() else 1

TASK_ID = 'working_memory_batch'

class PublicCases(ProjectCase):
    def batch(self, session, operations):
        return self.db.wm_batch(session, operations)

    def test_W01_public_batch_through_registered_tool(self):
        result = self.dispatch('working_memory_batch', {'session_id':'one', 'operations':[
            {'op':'set','key':'mode','value':'review'}, {'op':'load','content':'important','relevance':0.8}]})
        self.assertEqual(result.get('status'),'ok')
        self.assertEqual(len(result['operation_ids']),2)
        by_id={row['id']:row for row in result['items']}
        self.assertEqual(json.loads(by_id[result['operation_ids'][0]]['content']),{'key':'mode','value':'review'})
        self.assertEqual(by_id[result['operation_ids'][1]]['content'],'important')
        self.assertEqual(result['evicted_ids'],[])
        self.assertEqual(result['items'],self.db.wm_get('one'))
        self.assertEqual(len(self.invalidations),1)
        self.assertIn('cache_invalidation',result)

    def test_W02_public_exact_keys_and_stable_ids(self):
        one=self.db.wm_set('s','axb','first')
        two=self.db.wm_set('s','a_%','second')
        self.assertNotEqual(one,two)
        self.assertEqual(self.db.wm_set('s','a_%','replaced'),two)
        rows={json.loads(row['content'])['key']:row for row in self.db.wm_get('s')}
        self.assertEqual(set(rows),{'axb','a_%'})
        self.assertEqual(json.loads(rows['a_%']['content'])['value'],'replaced')

    def test_W03_public_end_of_batch_capacity(self):
        old=[self.raw_wm('s',f'old-{i}',1.0,i) for i in range(7)]
        result=self.batch('s',[{'op':'load','content':'new-low','relevance':0.1},{'op':'remove','wm_id':old[0]}])
        self.assertEqual(result['evicted_ids'],[])
        self.assertEqual(len(result['items']),7)
        self.assertIn('new-low',[row['content'] for row in result['items']])
        self.assertEqual(result['operation_ids'][1],old[0])

    def test_W04_public_rollback_and_no_invalidation(self):
        self.raw_wm('s','preserved');before=self.snapshot()
        result=self.dispatch('working_memory_batch',{'session_id':'s','operations':[
            {'op':'load','content':'must-roll-back'},{'op':'load','memory_id':999}]})
        self.assert_error(result)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.invalidations,[])

if __name__ == '__main__':
    raise SystemExit(run(PublicCases))
