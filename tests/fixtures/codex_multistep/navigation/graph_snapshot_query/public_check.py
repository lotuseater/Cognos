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

TASK_ID = 'graph_snapshot_query'

class PublicCases(ProjectCase):
    def views(self, start_id, **kwargs):
        lower = self.db.wizard_db_graph
        results = [self.db.traverse_knowledge_graph(start_id, **kwargs),
                   self.db.traverse_graph(start_id, **kwargs),
                   lower.traverse_knowledge_graph(self.db.get_db, start_id, **kwargs),
                   lower.traverse_graph(self.db.get_db, start_id, **kwargs)]
        tool = self.dispatch('traverse_knowledge_graph', {'start_id': start_id, **kwargs})
        self.assertEqual(tool.get('status'), 'ok')
        results.append({key: value for key,value in tool.items() if key != 'status'})
        for result in results[1:]:
            self.assertEqual(result, results[0])
        return results[0]

    def test_G01_public_mixed_sources(self):
        self.memory(1, links=[{'id':2,'relationship':'legacy'}]); self.memory(2); self.memory(3)
        self.edge(2, 3, 'new', 0.6)
        result = self.views(1)
        self.assertEqual([(row['id'],row['depth']) for row in result['nodes']], [(1,0),(2,1),(3,2)])
        self.assertEqual(result['edges'], [{'from':1,'to':2,'relationship':'legacy','weight':1.0}, {'from':2,'to':3,'relationship':'new','weight':0.6}])
        self.assertFalse(result['truncated'])

    def test_G02_public_incoming_orientation(self):
        self.memory(1); self.memory(2, links=[{'id':1,'relationship':'points'}]); self.memory(3)
        self.edge(3,2,'modern',0.75)
        result = self.views(1, direction='incoming')
        self.assertEqual([row['id'] for row in result['nodes']], [1,2,3])
        self.assertEqual([(row['from'],row['to']) for row in result['edges']], [(2,1),(3,2)])
        self.assertEqual([row['id'] for row in self.views(1, direction='outgoing')['nodes']], [1])

    def test_G03_public_depth_and_budget(self):
        for mid in (1,2,3,4): self.memory(mid)
        self.edge(1,3); self.edge(1,2); self.edge(2,4)
        result = self.views(1, depth=1, max_nodes=2)
        self.assertEqual([row['id'] for row in result['nodes']], [1,2])
        self.assertTrue(result['truncated'])
        self.assertEqual([(row['from'],row['to']) for row in result['edges']], [(1,2)])
        self.assertFalse(self.views(1, depth=1, max_nodes=3)['truncated'])

    def test_G04_public_rejected_tool_request(self):
        self.memory(1)
        before = self.snapshot()
        for args in ({'start_id':1,'max_nodes':0}, {'start_id':1,'depth':True}, {'start_id':1,'direction':'sideways'}):
            self.assert_error(self.dispatch('traverse_knowledge_graph', args))
        self.assertEqual(self.snapshot(), before)

if __name__ == '__main__':
    raise SystemExit(run(PublicCases))
