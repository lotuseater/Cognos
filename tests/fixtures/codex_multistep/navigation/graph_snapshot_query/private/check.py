"""Controller-only requirement checks. Do not copy into any solver workspace."""
from __future__ import annotations
import importlib.util
import json
import pathlib
import sys
from unittest import mock

PATH=pathlib.Path(__file__).resolve().parents[1]/'public_check.py'
spec=importlib.util.spec_from_file_location('graph_public_contract',PATH)
public=importlib.util.module_from_spec(spec);sys.modules[spec.name]=public;spec.loader.exec_module(public)

class Cases(public.PublicCases):
    _support_module=public

    def test_G05_positional_compatibility_and_metadata(self):
        self.memory(3)
        a=self.db.traverse_knowledge_graph(3, 0, str(self.db_path))
        b=self.db.traverse_graph(3, 0, 0.0, str(self.db_path))
        self.assertEqual(a,b)
        self.assertEqual(a['nodes'],[{'id':3,'title':'node-3','type':'semantic','category':'test','confidence':0.8,'project':'fixture','depth':0}])

    def test_G06_modern_precedence_before_filter(self):
        self.memory(1,links=[{'id':2,'relationship':'same'}]);self.memory(2)
        self.edge(1,2,'same',0.25)
        self.assertEqual(self.views(1,min_weight=0.5)['edges'],[])
        self.assertEqual(self.views(1)['edges'][0]['weight'],0.25)

    def test_G07_edge_identity_and_sort(self):
        self.memory(1,links=[{'id':2,'relationship':'z'},{'id':2,'relationship':'z'},{'id':2,'relationship':'a'}]);self.memory(2)
        self.edge(2,1,'back',0.4)
        result=self.views(1)
        self.assertEqual([(e['from'],e['to'],e['relationship']) for e in result['edges']],[(1,2,'a'),(1,2,'z'),(2,1,'back')])

    def test_G08_malformed_legacy_fragments(self):
        bad=[None,4,'x',{}, {'id':True,'relationship':'bad'},{'id':'2','relationship':'bad'},{'id':2,'relationship':''},{'id':2,'relationship':3},{'id':2,'relationship':'valid'}]
        self.memory(1,links=bad);self.memory(2);self.memory(3)
        with self.db.get_db() as conn:conn.execute('UPDATE structured_memory SET related_ids=? WHERE id=2',('{',))
        self.edge(2,3)
        self.assertEqual([n['id'] for n in self.views(1)['nodes']],[1,2,3])
        with self.db.get_db() as conn:conn.execute('UPDATE structured_memory SET related_ids=? WHERE id=1',('{"id":2}',))
        self.assertEqual([n['id'] for n in self.views(1)['nodes']],[1])

    def test_G09_dangling_endpoints(self):
        self.memory(1,links=[{'id':99,'relationship':'dangling'}]);self.memory(2)
        self.edge(1,99);self.edge(98,1);self.edge(1,2)
        result=self.views(1,direction='both')
        self.assertEqual([n['id'] for n in result['nodes']],[1,2])
        self.assertEqual(len(result['edges']),1)

    def test_G10_shortest_depth_cycles_and_both(self):
        for mid in (1,2,3,4,5):self.memory(mid)
        for source,target in ((1,2),(2,3),(3,4),(1,4),(4,5),(5,1)):self.edge(source,target)
        result=self.views(1,depth=2)
        self.assertEqual([(n['id'],n['depth']) for n in result['nodes']],[(1,0),(2,1),(4,1),(3,2),(5,2)])
        self.assertEqual([(n['id'],n['depth']) for n in self.views(1,depth=1,direction='both')['nodes']],[(1,0),(2,1),(4,1),(5,1)])

    def test_G11_global_frontier_order_before_budget(self):
        for mid in (1,2,3,4,9):self.memory(mid)
        for source,target in ((1,2),(1,3),(2,9),(3,4)):self.edge(source,target)
        result=self.views(1,max_nodes=4)
        self.assertEqual([n['id'] for n in result['nodes']],[1,2,3,4])
        self.assertTrue(result['truncated'])

    def test_G12_induced_edges_include_boundary_links(self):
        for mid in (1,2,3,4):self.memory(mid)
        for source,target in ((1,2),(1,3),(2,3),(3,2),(2,4)):self.edge(source,target)
        result=self.views(1,depth=1)
        self.assertEqual([(e['from'],e['to']) for e in result['edges']],[(1,2),(1,3),(2,3),(3,2)])

    def test_G13_inclusive_weight_threshold(self):
        for mid in (1,2,3,4):self.memory(mid)
        self.edge(1,2,weight=0.5);self.edge(2,3,weight=0.49);self.edge(1,4,weight=0)
        self.assertEqual([n['id'] for n in self.views(1,min_weight=0.5)['nodes']],[1,2])
        self.assertEqual([n['id'] for n in self.views(1,min_weight=0)['nodes']],[1,2,4,3])

    def test_G14_truncation_is_reachable_omission(self):
        for mid in range(1,7):self.memory(mid)
        self.edge(1,2);self.edge(2,3);self.edge(5,6)
        self.assertFalse(self.views(1,depth=0,max_nodes=1)['truncated'])
        self.assertFalse(self.views(1,depth=1,max_nodes=2)['truncated'])
        self.assertTrue(self.views(1,depth=2,max_nodes=2)['truncated'])

    def test_G15_depth_zero_root_and_self_link(self):
        self.memory(1,links=[{'id':1,'relationship':'self'},{'id':2,'relationship':'other'}]);self.memory(2)
        result=self.views(1,depth=0)
        self.assertEqual([n['id'] for n in result['nodes']],[1])
        self.assertEqual(result['edges'],[{'from':1,'to':1,'relationship':'self','weight':1.0}])
        self.assertFalse(result['truncated'])

    def test_G16_missing_root_empty_even_incoming(self):
        self.memory(1);self.edge(1,99)
        self.assertEqual(self.views(99,direction='both'),{'nodes':[],'edges':[],'truncated':False})

    def test_G17_strict_argument_validation_all_layers(self):
        self.memory(1)
        bad=[{'start_id':0},{'start_id':True},{'start_id':'1'},{'depth':-1},{'depth':1.2},{'max_nodes':False},{'max_nodes':'2'},
             {'min_weight':-0.1},{'min_weight':float('nan')},{'min_weight':float('inf')},{'min_weight':True},{'direction':None}]
        before=self.snapshot()
        for change in bad:
            args={'start_id':1,**change}
            for function in (self.db.traverse_knowledge_graph,self.db.traverse_graph):
                with self.assertRaises(ValueError):function(**args)
            for function in (self.db.wizard_db_graph.traverse_knowledge_graph,self.db.wizard_db_graph.traverse_graph):
                with self.assertRaises(ValueError):function(self.db.get_db,**args)
            self.assert_error(self.dispatch('traverse_knowledge_graph',args))
        self.assertEqual(self.snapshot(),before)

    def test_G18_tool_schema_and_uncast_values(self):
        tool=next(t for t in self.server.TOOLS if t['name']=='traverse_knowledge_graph')
        props=tool['inputSchema']['properties']
        self.assertEqual(set(props['direction']['enum']),{'outgoing','incoming','both'})
        for name in ('start_id','depth','max_nodes'):self.assertEqual(props[name]['type'],'integer')
        self.assertEqual(props['min_weight']['type'],'number')
        self.assertIn('start_id',tool['inputSchema']['required'])
        self.memory(1)
        self.assert_error(self.dispatch('traverse_knowledge_graph',{'start_id':'1'}))

    def test_G19_queries_are_read_only_and_input_unchanged(self):
        self.memory(1,links=[{'id':2,'relationship':'old'}]);self.memory(2);self.edge(1,2)
        args={'start_id':1,'direction':'both','max_nodes':1};before=self.snapshot();original=dict(args)
        self.views(1,direction='both');self.dispatch('traverse_knowledge_graph',args)
        self.assertEqual(args,original);self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.invalidations,[])

    def test_G20_explicit_db_routing_and_unrelated_operations(self):
        self.memory(1);self.memory(2)
        self.assertTrue(self.db.add_edge(1,2,'preserved',weight=0.7))
        self.assertFalse(self.db.add_edge(1,2,'preserved',weight=0.4))
        self.assertEqual(self.db.get_neighbors(1,'outgoing')[0]['weight'],0.7)
        alternate=self.base/'other.sqlite';self.db.init_db(str(alternate))
        for function in (self.db.traverse_knowledge_graph,self.db.traverse_graph):
            self.assertEqual(function(1,db_path=str(alternate)),{'nodes':[],'edges':[],'truncated':False})
        self.assertEqual(len(self.views(1)['edges']),1)

if __name__=='__main__':
    raise SystemExit(public.run(Cases))
