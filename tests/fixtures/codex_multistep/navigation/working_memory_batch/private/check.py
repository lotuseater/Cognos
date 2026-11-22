"""Controller-only requirement checks. Do not copy into any solver workspace."""
from __future__ import annotations
import copy
import importlib.util
import json
import pathlib
import sqlite3
import sys
from unittest import mock

PATH=pathlib.Path(__file__).resolve().parents[1]/'public_check.py'
spec=importlib.util.spec_from_file_location('wm_public_contract',PATH)
public=importlib.util.module_from_spec(spec);sys.modules[spec.name]=public;spec.loader.exec_module(public)

class Cases(public.PublicCases):
    _support_module=public

    def test_W05_public_facade_and_schema(self):
        one=self.db.wm_batch('facade',[{'op':'load','content':'first'}])
        self.assertEqual(one['items'][0]['content'],'first')
        self.assertEqual(one['items'],self.db.wm_get('facade'))
        tool=next(t for t in self.server.TOOLS if t['name']=='working_memory_batch')
        schema=tool['inputSchema'];self.assertEqual(set(schema['required']),{'session_id','operations'})
        self.assertEqual(schema['properties']['operations']['type'],'array')
        self.assertEqual(set(schema['properties']['operations']['items']['properties']['op']['enum']),{'load','set','remove'})

    def test_W06_session_isolation_and_cross_session_remove(self):
        foreign=self.raw_wm('other','untouched');local=self.raw_wm('s','original')
        before=self.snapshot()
        with self.assertRaises(ValueError):self.batch('s',[{'op':'set','key':'mode','value':'new'},{'op':'remove','wm_id':foreign}])
        self.assertEqual(self.snapshot(),before)
        result=self.batch('s',[{'op':'remove','wm_id':local}])
        self.assertEqual(result['items'],[]);self.assertEqual(self.db.wm_get('other')[0]['id'],foreign)

    def test_W07_ordered_repeated_set_reuses_identity(self):
        ticks=iter([10,20,30,40,50])
        with mock.patch.object(self.db.wizard_db_working_memory.time,'time',side_effect=lambda:next(ticks)):
            result=self.batch('s',[{'op':'set','key':'x','value':'one'},{'op':'set','key':'x','value':'two','relevance':0.3},{'op':'set','key':'quoted "雪_%','value':''}])
        self.assertEqual(len({row['added_at'] for row in result['items']}),1)
        self.assertEqual(result['operation_ids'][0],result['operation_ids'][1])
        self.assertEqual(len(result['items']),2)
        row=next(row for row in result['items'] if json.loads(row['content'])['key']=='x')
        self.assertEqual(json.loads(row['content'])['value'],'two');self.assertEqual(row['relevance'],0.3)

    def test_W08_legacy_duplicate_keys_collapse_to_lowest_id(self):
        first=self.raw_wm('s','{"value":"old","key":"x"}',0.1)
        duplicate=self.raw_wm('s','{"key": "x", "value": "duplicate", "extra": 1}',0.9)
        other=self.raw_wm('elsewhere','{"key":"x","value":"safe"}')
        before=self.snapshot()
        with self.assertRaises(ValueError):self.batch('s',[{'op':'set','key':'x','value':'must-roll-back'},{'op':'remove','wm_id':9999}])
        self.assertEqual(self.snapshot(),before)
        result=self.batch('s',[{'op':'set','key':'x','value':'final'}])
        self.assertEqual(result['operation_ids'],[first]);self.assertEqual([row['id'] for row in result['items']],[first])
        self.assertEqual(result['evicted_ids'],[])
        self.assertEqual(self.db.wm_get('elsewhere')[0]['id'],other)
        self.assertNotIn(duplicate,[row['id'] for row in result['items']])

    def test_W09_keyed_rows_exempt_from_capacity(self):
        keyed=[self.raw_wm('s',json.dumps({'key':f'k{i}','value':'v'}),0.0,1) for i in range(3)]
        ordinary=[self.raw_wm('s',f'ordinary-{i}',0.5,i) for i in range(7)]
        result=self.batch('s',[{'op':'load','content':'new-high','relevance':1.0}])
        self.assertEqual(len(result['items']),10)
        self.assertTrue(set(keyed).issubset({row['id'] for row in result['items']}))
        self.assertEqual(result['evicted_ids'],[ordinary[0]])

    def test_W10_capacity_order_and_sorted_eviction_ids(self):
        ids=[self.raw_wm('s',f'tie-{i}',0.6,77) for i in range(10)]
        with mock.patch.object(self.db.wizard_db_working_memory.time,'time',return_value=0.077):
            result=self.batch('s',[{'op':'load','content':'newest-tie','relevance':0.6}])
        newest=result['operation_ids'][0]
        self.assertEqual([row['id'] for row in result['items']],[newest]+list(reversed(ids[4:])))
        self.assertEqual(result['evicted_ids'],ids[:4])
        many=self.batch('fresh',[{'op':'load','content':f'new-{i}','relevance':0.2} for i in range(9)])
        self.assertEqual(len(many['operation_ids']),9)
        self.assertEqual(many['evicted_ids'],many['operation_ids'][:2])
        self.assertEqual({row['id'] for row in many['items']},set(many['operation_ids'][2:]))

    def test_W11_remove_key_and_content_result_ids(self):
        key=self.raw_wm('s','{"key":"flag","value":"on"}');ordinary=self.raw_wm('s','ordinary')
        result=self.batch('s',[{'op':'remove','wm_id':key},{'op':'remove','wm_id':ordinary},{'op':'load','content':'replacement'}])
        self.assertEqual(result['operation_ids'][:2],[key,ordinary]);self.assertEqual(len(result['items']),1)
        self.assertEqual(result['evicted_ids'],[])
        before=self.snapshot()
        with self.assertRaises(ValueError):self.batch('s',[{'op':'remove','wm_id':result['operation_ids'][-1]},{'op':'remove','wm_id':key}])
        self.assertEqual(self.snapshot(),before)

    def test_W12_memory_hydration_and_content_override(self):
        self.memory(5,title='Long',content='x'*350)
        result=self.batch('s',[{'op':'load','memory_id':5},{'op':'load','memory_id':5,'content':'override'}])
        self.assertEqual({row['content'] for row in result['items']},{'Long: '+'x'*300,'override'})
        self.assertEqual({row['memory_id'] for row in result['items']},{5})
        self.assertEqual(self.db.get_memory(5)['content'],'x'*350)

    def test_W13_missing_memory_even_with_content_is_atomic(self):
        self.raw_wm('s','old');before=self.snapshot()
        with self.assertRaises(ValueError):self.batch('s',[{'op':'load','content':'first'},{'op':'load','memory_id':404,'content':'cannot-dangle'}])
        self.assertEqual(self.snapshot(),before)

    def test_W14_validation_shapes_and_error_contract(self):
        self.raw_wm('s','old');before=self.snapshot()
        for session,operations in [('',[]),('   ',[]),(None,[]),('s',None),('s',{}),('s',[None]),('s',[{'op':'unknown'}]),
            ('s',[{'op':'set','key':'','value':'v'}]),('s',[{'op':'set','key':'x','value':3}]),('s',[{'op':'load'}]),
            ('s',[{'op':'load','content':''}]),('s',[{'op':'load','content':False}])]:
            with self.assertRaises(ValueError):self.batch(session,operations)
            self.assert_error(self.dispatch('working_memory_batch',{'session_id':session,'operations':operations}))
        self.assertEqual(self.snapshot(),before);self.assertEqual(self.invalidations,[])

    def test_W15_strict_numeric_and_identifier_validation(self):
        self.memory(1);old=self.raw_wm('s','old');before=self.snapshot()
        bad=[{'op':'load','content':'x','relevance':v} for v in (True,'0.5',-0.1,1.01,float('nan'),float('inf'))]
        bad += [{'op':'load','memory_id':v} for v in (True,'1',0,-1,1.2)]
        bad += [{'op':'remove','wm_id':v} for v in (True,str(old),0,-1,1.2)]
        for operation in bad:
            with self.assertRaises(ValueError):self.batch('s',[{'op':'set','key':'transient','value':'v'},operation])
            self.assertEqual(self.snapshot(),before)
        result=self.batch('s',[{'op':'load','content':'zero','relevance':0},{'op':'set','key':'one','value':'v','relevance':1}])
        self.assertEqual(len(result['operation_ids']),2)

    def test_W16_late_storage_error_rolls_back(self):
        self.raw_wm('s','{"key":"flag","value":"old"}');before=self.snapshot()
        with self.db.get_db() as conn:
            conn.execute("CREATE TRIGGER abort_fixture BEFORE INSERT ON working_memory WHEN NEW.content='explode' BEGIN SELECT RAISE(ABORT, 'forced storage error'); END")
        with self.assertRaises(sqlite3.DatabaseError):self.batch('s',[{'op':'set','key':'flag','value':'new'},{'op':'load','content':'explode'}])
        self.assertEqual(self.snapshot(),before)
        self.assert_error(self.dispatch('working_memory_batch',{'session_id':'s','operations':[{'op':'set','key':'flag','value':'new'},{'op':'load','content':'explode'}]}))
        self.assertEqual(self.snapshot(),before);self.assertEqual(self.invalidations,[])

    def test_W17_invalidation_after_successful_commit_once(self):
        observed=[]
        def invalidate():
            observed.append([row['content'] for row in self.db.wm_get('s')]);return {'deleted':9}
        with mock.patch.object(self.server,'_invalidate_current_project_memory_cache',invalidate):
            result=self.dispatch('working_memory_batch',{'session_id':'s','operations':[{'op':'load','content':'a'},{'op':'load','content':'b'}]})
        self.assertEqual(result['status'],'ok');self.assertEqual(result['cache_invalidation'],{'deleted':9})
        self.assertEqual(len(observed),1);self.assertEqual(set(observed[0]),{'a','b'})

    def test_W18_explicit_db_path_and_other_tables_preserved(self):
        self.memory(1);self.memory(2);self.edge(1,2);before=self.snapshot()
        alternate=self.base/'other.sqlite';self.db.init_db(str(alternate))
        result=self.db.wm_batch('s',[{'op':'load','content':'elsewhere'}],db_path=str(alternate))
        self.assertEqual(result['items'][0]['content'],'elsewhere')
        self.assertEqual(self.db.wm_get('s'),[]);self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.db.wm_get('s',str(alternate)),result['items'])

    def test_W19_scalar_compatibility_capacity_and_clear(self):
        key=self.db.wm_set('s','flag','v',0.0)
        self.assertEqual(self.db.wm_load('s'),-1);self.assertEqual(self.db.wm_load('s',999),-1)
        ids=[self.db.wm_load('s',content=f'row-{i}',relevance=0.5) for i in range(8)]
        rows=self.db.wm_get('s');self.assertEqual(len(rows),8);self.assertIn(key,[row['id'] for row in rows])
        self.assertNotIn(ids[0],[row['id'] for row in rows])
        self.db.wm_update_relevance(key,1.0)
        self.assertEqual(self.db.wm_get('s')[0]['id'],key)
        other=self.db.wm_set('other','flag','preserve');self.db.wm_clear('s')
        self.assertEqual(self.db.wm_get('s'),[]);self.assertEqual(self.db.wm_get('other')[0]['id'],other)

    def test_W20_empty_batch_is_read_only_without_trim(self):
        for i in range(8):self.raw_wm('s',f'existing-{i}')
        before=self.snapshot();result=self.batch('s',[])
        self.assertEqual(result['operation_ids'],[]);self.assertEqual(result['evicted_ids'],[]);self.assertEqual(len(result['items']),8)
        tool=self.dispatch('working_memory_batch',{'session_id':'s','operations':[]})
        self.assertEqual(tool['status'],'ok');self.assertNotIn('cache_invalidation',tool)
        self.assertEqual(self.invalidations,[]);self.assertEqual(self.snapshot(),before)

    def test_W21_request_immutability_and_snapshot_return(self):
        operations=[{'op':'set','key':'mode','value':'x'},{'op':'load','content':'body','relevance':0.4}]
        before=copy.deepcopy(operations);result=self.batch('s',operations)
        self.assertEqual(operations,before)
        returned=copy.deepcopy(result['items'])
        self.db.wm_set('s','mode','changed')
        self.assertEqual(result['items'],returned)

    def test_W22_get_capacity_and_legacy_shape_recognition(self):
        self.memory(1)
        self.raw_wm('s','{"key":"proper","value":"yes","extra":1}')
        self.raw_wm('s','{"key":"backed","value":"yes"}',memory_id=1)
        self.raw_wm('s','{"key":"bad","value":3}')
        self.raw_wm('s','{"key":"","value":"v"}')
        self.raw_wm('s','["not","keyed"]')
        result=self.dispatch('working_memory_get',{'session_id':'s'})
        self.assertEqual(result['count'],5);self.assertEqual(result['keyed_count'],1);self.assertEqual(result['capacity'],'4/7')
        self.assertEqual([row['id'] for row in result['items']],sorted([row['id'] for row in result['items']],reverse=True))

if __name__=='__main__':
    raise SystemExit(public.run(Cases))
