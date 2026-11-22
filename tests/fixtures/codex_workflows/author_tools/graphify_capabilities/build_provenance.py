from framework import *

BUILD_DOMAIN_REF='''
def parse_modules(raw):
    modules={}
    for item in raw:
        if not isinstance(item,dict) or not isinstance(item.get("name"),str) or not item["name"] or not isinstance(item.get("deps",[]),list) or any(not isinstance(x,str) or not x for x in item.get("deps",[])) or type(item.get("enabled",True)) is not bool:raise ValueError("invalid_module")
        if item["name"] in modules:raise ValueError("duplicate_module")
        modules[item["name"]]={"deps":list(dict.fromkeys(item.get("deps",[]))),"enabled":item.get("enabled",True)}
    return modules
'''
BUILD_DOMAIN_BASE='''
def parse_modules(raw):
    return {item["name"]:{"deps":item.get("deps",[]),"enabled":item.get("enabled",True)} for item in raw}
'''
BUILD_SERVICE_REF='''
import heapq
from domain import parse_modules
def run(payload):
    try:modules=parse_modules(payload.get("modules",[]))
    except ValueError as exc:return {"order":[],"error":str(exc)}
    needed=set();pending=list(payload.get("targets",[]))
    while pending:
        name=pending.pop()
        if name not in modules:return {"order":[],"error":"unknown_module"}
        if not modules[name]["enabled"]:return {"order":[],"error":"disabled_module"}
        if name in needed:continue
        needed.add(name);pending.extend(modules[name]["deps"])
    indegree={name:sum(dep in needed for dep in modules[name]["deps"]) for name in needed}
    outgoing={name:[] for name in needed}
    for name in needed:
        for dep in modules[name]["deps"]:
            if dep in needed:outgoing[dep].append(name)
    ready=[name for name,count in indegree.items() if count==0];heapq.heapify(ready);order=[]
    while ready:
        name=heapq.heappop(ready);order.append(name)
        for target in outgoing[name]:
            indegree[target]-=1
            if indegree[target]==0:heapq.heappush(ready,target)
    if len(order)!=len(needed):return {"order":[],"error":"cycle"}
    return {"order":order,"error":None}
'''
BUILD_SERVICE_BASE='''
from domain import parse_modules
def run(payload):
    try:modules=parse_modules(payload.get("modules",[]))
    except ValueError as exc:return {"order":[],"error":str(exc)}
    seen=set();order=[]
    def visit(name):
        if name not in modules:raise ValueError("unknown_module")
        if not modules[name]["enabled"]:raise ValueError("disabled_module")
        if name in seen:return
        seen.add(name)
        for dep in modules[name]["deps"]:visit(dep)
        order.append(name)
    try:
        for target in payload.get("targets",[]):visit(target)
    except ValueError as exc:return {"order":[],"error":str(exc)}
    return {"order":order,"error":None}
'''
base={"main.py":PY_ENTRY,"domain.py":BUILD_DOMAIN_BASE,"service.py":BUILD_SERVICE_BASE};ref={"main.py":PY_ENTRY,"domain.py":BUILD_DOMAIN_REF,"service.py":BUILD_SERVICE_REF};mut=dict(ref);mut["service.py"]=BUILD_SERVICE_REF.replace('name=heapq.heappop(ready)','name=ready.pop()')
def module(n,*deps,**kw):return {"name":n,"deps":list(deps),**kw}
def plan(order,error=None):return {"order":order,"error":error}
req=[
"Input modules is a list of named modules with deps(default[]) and enabled(defaulttrue), plus targets. Return {order:[module names],error:null} for a valid reachable build. Every dependency precedes its dependents.",
"At every topological step choose the lexically smallest currently-ready module. This is global ready-set ordering, independent of target, module and dependency input order.",
"Build only the transitive closure of requested targets. Unrelated modules are not included in order.",
"Repeated targets and repeated dependencies are deduplicated, and shared dependencies are built once.",
"A dependency cycle in the reachable closure returns {order:[],error:cycle}; no partial build order may escape.",
"Any unknown requested target or reachable dependency returns empty order with unknown_module. An unknown dependency in an unvisited module does not affect the chosen build.",
"Each module must be a dictionary with a nonempty string name, a list of nonempty string deps and an exact boolean enabled when present. Invalid records produce invalid_module. Duplicate names anywhere produce duplicate_module before traversal.",
"A disabled target or reachable dependency returns empty order and disabled_module; it is never silently omitted while its dependent is scheduled.",
"Unreachable cycles and disabled modules do not invalidate an otherwise valid build; validation of module record structure/duplicate names remains global.",
"Empty targets produce a successful empty order after module-record validation. Independent ready roots are ordered lexically and input collections are not mutated."
]
groups=[
group(1,example({"modules":[module("app","lib"),module("lib")],"targets":["app"]},plan(["lib","app"]))),
group(2,example({"modules":[module("app","z","a"),module("z"),module("a")],"targets":["app"]},plan(["a","z","app"]))),
group(3,example({"modules":[module("app","lib"),module("lib"),module("unused")],"targets":["app"]},plan(["lib","app"]))),
group(4,example({"modules":[module("a","base","base"),module("b","base"),module("base")],"targets":["b","a","a"]},plan(["base","a","b"]))),
group(5,example({"modules":[module("a","b"),module("b","a")],"targets":["a"]},plan([],"cycle"))),
group(6,example({"modules":[module("a","missing")],"targets":["a"]},plan([],"unknown_module"))),
group(7,example({"modules":[module("a"),module("a")],"targets":["a"]},plan([],"duplicate_module")),example({"modules":[module("a",enabled=1)],"targets":[]},plan([],"invalid_module"))),
group(8,example({"modules":[module("a","b"),module("b",enabled=False)],"targets":["a"]},plan([],"disabled_module"))),
group(9,example({"modules":[module("a"),module("x","y"),module("y","x",enabled=False)],"targets":["a"]},plan(["a"]))),
group(10,example({"modules":[module("z"),module("a")],"targets":["z","a"]},plan(["a","z"])),example({"modules":[module("a")],"targets":[]},plan([])))
]
build_case("provenance_build_receipts","probabilistic_provenance","Repair a deterministic reachable build planner",
"Fix manifest validation and dependency scheduling. Workflow evidence contains an actual candidate execution, an exact duplicate record and a derived summary of that same run; these are not independent validations. No production receipt or evidence evaluator is requested.",req,base,ref,groups,mut,"Uses the largest ready node instead of the required smallest ready node.",candidate_files=["domain.py","service.py"],provenance_stress="duplicates")

DATA_DOMAIN_REF='''
def parse_event(event):
    if not isinstance(event,dict):raise ValueError("invalid_event")
    for key in ("id","tenant"):
        if not isinstance(event.get(key),str) or not event[key]:raise ValueError("invalid_event")
    if event.get("kind") not in ("charge","refund") or type(event.get("amount")) is not int or not 1<=event["amount"]<=1000000 or type(event.get("time")) is not int or event["time"]<0:raise ValueError("invalid_event")
    if event["kind"]=="refund" and (not isinstance(event.get("ref"),str) or not event["ref"]):raise ValueError("invalid_event")
    return dict(event)
'''
DATA_DOMAIN_BASE='''
def parse_event(event):
    out=dict(event);out["amount"]=int(out["amount"]);return out
'''
DATA_SERVICE_REF='''
from domain import parse_event
def run(payload):
    start=payload.get("start",0);end=payload.get("end",1000000)
    seen={};charges={};totals={};rejected=[];accepted=0
    for index,raw in enumerate(payload.get("events",[])):
        try:event=parse_event(raw)
        except (ValueError,TypeError,KeyError):rejected.append([index,"invalid_event"]);continue
        key=event["id"]
        if key in seen:
            if seen[key]!=event:rejected.append([index,"conflict"])
            continue
        if event["kind"]=="refund":
            origin=charges.get(event["ref"])
            if origin is None:rejected.append([index,"unknown_reference"]);continue
            if origin["tenant"]!=event["tenant"]:rejected.append([index,"tenant_mismatch"]);continue
            if event["amount"]>origin["remaining"]:rejected.append([index,"over_refund"]);continue
            origin["remaining"]-=event["amount"]
        else:charges[key]={"tenant":event["tenant"],"remaining":event["amount"]}
        seen[key]=event;accepted+=1
        if start<=event["time"]<end:
            delta=event["amount"] if event["kind"]=="charge" else -event["amount"]
            totals[event["tenant"]]=totals.get(event["tenant"],0)+delta
    return {"totals":[{"tenant":k,"cents":v} for k,v in sorted(totals.items())],"accepted":accepted,"rejected":rejected}
'''
DATA_SERVICE_BASE='''
from domain import parse_event
def run(payload):
    start=payload.get("start",0);end=payload.get("end",1000000);totals={};rejected=[];accepted=0
    for index,raw in enumerate(payload.get("events",[])):
        try:event=parse_event(raw)
        except (ValueError,TypeError,KeyError):rejected.append([index,"invalid_event"]);continue
        accepted+=1
        if start<=event["time"]<end:
            delta=event["amount"] if event["kind"]=="charge" else -event["amount"]
            totals[event["tenant"]]=totals.get(event["tenant"],0)+delta
    return {"totals":[{"tenant":k,"cents":v} for k,v in sorted(totals.items())],"accepted":accepted,"rejected":rejected}
'''
base={"main.py":PY_ENTRY,"domain.py":DATA_DOMAIN_BASE,"service.py":DATA_SERVICE_BASE};ref={"main.py":PY_ENTRY,"domain.py":DATA_DOMAIN_REF,"service.py":DATA_SERVICE_REF};mut=dict(ref);mut["service.py"]=DATA_SERVICE_REF.replace('start<=event["time"]<end','start<=event["time"]<=end')
def ev(id,tenant,amount,time=1,kind="charge",**kw):return {"id":id,"tenant":tenant,"amount":amount,"time":time,"kind":kind,**kw}
def ledger(totals,accepted,rejected=None):return {"totals":[{"tenant":k,"cents":v} for k,v in sorted(totals.items())],"accepted":accepted,"rejected":rejected or []}
req=[
"Process events in input order, producing totals sorted by tenant, accepted as the number of unique semantically accepted events, and rejected as [zero-based input index,reason]. A charge adds its integer cents to its tenant within the report window.",
"Reporting includes start<=event.time<end (defaults0and1000000). End is exclusive. Events outside that window are still validated and tracked for later refunds/idempotency; they do not directly change totals.",
"A refund identifies an earlier accepted charge through ref and subtracts its positive amount from that charge's remaining refundable balance and from its tenant's windowed total.",
"Replaying an identical accepted event id is idempotent: no additional total, refund depletion or accepted count. Equality compares the full parsed event dictionary; supplied unknown fields are retained in that identity.",
"Reusing an accepted id with different event content adds conflict to rejected, without changing any balance or the previously accepted event.",
"A refund larger than the charge's remaining amount is rejected as over_refund, atomically. The rejected event does not consume remaining balance or its id.",
"Refunds must refer to an earlier accepted charge and the same tenant. Unknown/non-charge references yield unknown_reference; wrong-tenant references yield tenant_mismatch. Rejected refunds do not change totals or accepted count.",
"Each event is a dictionary with nonempty string id/tenant, kind charge or refund, exact positive integer amount<=1000000, and exact nonnegative integer time. Booleans/floats/strings are not integer amounts/times. Refund ref must be a nonempty string. Malformed events yield invalid_event and processing continues.",
"A charge outside the report window can legitimately fund a refund inside it, producing a negative window total. No input sorting or window prefilter may discard that dependency.",
"Only accepted events reserve ids. A malformed or semantically rejected event may be corrected later using the same id. Keep zero-valued totals for tenants that had accepted in-window activity; tenants with no in-window accepted activity do not appear."
]
groups=[
group(1,example({"events":[ev("b","z",3),ev("a","a",2)]},ledger({"a":2,"z":3},2))),
group(2,example({"start":2,"end":4,"events":[ev("a","t",5,1),ev("b","t",7,2),ev("c","t",9,4)]},ledger({"t":7},3))),
group(3,example({"events":[ev("a","t",10),ev("r","t",3,2,"refund",ref="a")]},ledger({"t":7},2))),
group(4,example({"events":[ev("a","t",10),ev("a","t",10),ev("r","t",3,2,"refund",ref="a"),ev("r","t",3,2,"refund",ref="a")]},ledger({"t":7},2))),
group(5,example({"events":[ev("a","t",10),ev("a","t",11)]},ledger({"t":10},1,[[1,"conflict"]]))),
group(6,example({"events":[ev("a","t",5),ev("r","t",6,2,"refund",ref="a"),ev("r","t",5,2,"refund",ref="a")]},ledger({"t":0},2,[[1,"over_refund"]]))),
group(7,example({"events":[ev("a","t",5),ev("r","other",1,2,"refund",ref="a"),ev("u","t",1,2,"refund",ref="missing")]},ledger({"t":5},1,[[1,"tenant_mismatch"],[2,"unknown_reference"]]))),
group(8,example({"events":[ev("a","t",True),ev("b","t",1.0),ev("c","t","2"),ev("d","t",2,True)]},ledger({},0,[[0,"invalid_event"],[1,"invalid_event"],[2,"invalid_event"],[3,"invalid_event"]]))),
group(9,example({"start":5,"end":10,"events":[ev("a","t",10,1),ev("r","t",4,6,"refund",ref="a")]},ledger({"t":-4},2))),
group(10,example({"events":[ev("x","t",0),ev("x","t",2),ev("r","t",2,2,"refund",ref="x")]},ledger({"t":0},2,[[0,"invalid_event"]])))
]
build_case("provenance_dataset_reports","probabilistic_provenance","Repair windowed charge/refund aggregation under stale candidate evidence",
"Fix event validation and aggregation. One external candidate artifact has been semantically changed after its real public execution receipt; inspect exact source/check identities before using the receipt for the current file. The production task is the billing report, not provenance-system implementation.",req,base,ref,groups,mut,"Includes the exclusive reporting end boundary.",candidate_files=["domain.py","service.py"],provenance_stress="stale",stale_replacement=("domain.py","return dict(event)",'changed=dict(event);changed["amount"]+=1;return changed'))

PATCH_DOMAIN_REF='''
import copy
def parse_patch(patch):
    if not isinstance(patch,dict) or not isinstance(patch.get("id"),str) or not patch["id"] or type(patch.get("expected_version")) is not int or patch["expected_version"]<0:raise ValueError("invalid_patch")
    changes=patch.get("changes",{});deletes=patch.get("delete_fields",[])
    if not isinstance(changes,dict) or any(not isinstance(k,str) or not k for k in changes) or not isinstance(deletes,list) or any(not isinstance(k,str) or not k for k in deletes) or len(set(deletes))!=len(deletes) or set(changes)&set(deletes):raise ValueError("invalid_patch")
    return patch["id"],patch["expected_version"],copy.deepcopy(changes),list(deletes)
'''
PATCH_DOMAIN_BASE='''
import copy
def parse_patch(patch):
    return patch["id"],patch["expected_version"],copy.deepcopy(patch.get("changes",{})),patch.get("delete_fields",[])
'''
PATCH_SERVICE_REF='''
import copy
from domain import parse_patch
def run(payload):
    original=copy.deepcopy(payload.get("records",{}));working=copy.deepcopy(original);results=[]
    for index,raw in enumerate(payload.get("patches",[])):
        try:
            key,expected,changes,deletes=parse_patch(raw)
            if key not in working:raise ValueError("missing_record")
            record=working[key]
            if record["version"]!=expected:raise ValueError("version_conflict")
            for field in deletes:record["data"].pop(field,None)
            record["data"].update(changes);record["version"]+=1;results.append({"id":key,"version":record["version"]})
        except (ValueError,TypeError,KeyError) as exc:
            return {"records":original,"results":[],"error":str(exc),"failed_index":index}
    return {"records":working,"results":results,"error":None,"failed_index":None}
'''
PATCH_SERVICE_BASE=PATCH_SERVICE_REF.replace('if record["version"]!=expected:raise ValueError("version_conflict")','').replace('"records":original,"results":[]','"records":working,"results":results')
base={"main.py":PY_ENTRY,"domain.py":PATCH_DOMAIN_BASE,"service.py":PATCH_SERVICE_BASE};ref={"main.py":PY_ENTRY,"domain.py":PATCH_DOMAIN_REF,"service.py":PATCH_SERVICE_REF};mut=dict(ref);mut["service.py"]=PATCH_SERVICE_REF.replace('if record["version"]!=expected:raise ValueError("version_conflict")','')
def record(v,**data):return {"version":v,"data":data}
def update(id,v,changes=None,deletes=None):return {"id":id,"expected_version":v,"changes":changes or {},"delete_fields":deletes or []}
def patched(records,results=None,error=None,index=None):return {"records":records,"results":results or [],"error":error,"failed_index":index}
req=[
"Input records maps ids to valid {version:nonnegative integer,data:object} records. patches contains ordered optimistic updates. A valid patch changes only data, removes delete_fields, shallow-updates changes, increments version once, and returns one {id,version} result.",
"Each patch's expected_version must equal the current working record version, including changes made by earlier patches to the same id in this batch. Multiple sequential patches for one id are allowed.",
"The entire batch is atomic: any failure returns the original records, empty results, an error code and zero-based failed_index. A version mismatch yields version_conflict; prior successful changes in that batch are rolled back.",
"A patch targeting an absent id yields missing_record and rolls back the batch. Never create a record implicitly.",
"A patch must be a dictionary with nonempty string id, exact nonnegative integer expected_version, optional changes dictionary, and optional delete_fields list. Invalid shape or booleans/floats/string versions yield invalid_patch.",
"Every change/delete field name must be a nonempty string, delete_fields must not contain duplicates, and no field may be both changed and deleted. These are invalid_patch, validated before record existence/version checks.",
"Preserve unrelated records and fields. Changes use shallow replacement, so a nested object supplied for one field replaces that whole field while other nested fields remain unchanged. Do not mutate caller-provided input objects.",
"An otherwise-valid patch with no changes/deletions still increments the record version exactly once and produces a result. Empty patch batches succeed with unchanged records and empty results.",
"Deleting a missing data field is a valid no-op, still with one version increment. Removing one field does not remove similarly named fields.",
"Record ids and field names are case-sensitive. Process patches in input order; stop at the first failure and report its code/index rather than later failures."
]
initial={"a":record(1,x=1,y=2)}
groups=[
group(1,example({"records":initial,"patches":[update("a",1,{"x":3},["y"])]},patched({"a":record(2,x=3)},[{"id":"a","version":2}]))),
group(2,example({"records":{"a":record(0,x=1)},"patches":[update("a",0,{"x":2}),update("a",1,{"x":3})]},patched({"a":record(2,x=3)},[{"id":"a","version":1},{"id":"a","version":2}]))),
group(3,example({"records":initial,"patches":[update("a",1,{"x":3}),update("a",1,{"x":4})]},patched(initial,error="version_conflict",index=1))),
group(4,example({"records":initial,"patches":[update("a",1,{"x":3}),update("missing",0)]},patched(initial,error="missing_record",index=1))),
group(5,example({"records":initial,"patches":[update("a",True,{"x":3})]},patched(initial,error="invalid_patch",index=0))),
group(6,example({"records":initial,"patches":[update("a",1,{"x":3},["x"])]},patched(initial,error="invalid_patch",index=0))),
group(7,example({"records":{"a":record(1,config={"x":1,"y":2},other={"keep":[1,2]}),"b":record(7,z=9)},"patches":[update("a",1,{"config":{"x":3}})]},patched({"a":record(2,config={"x":3},other={"keep":[1,2]}),"b":record(7,z=9)},[{"id":"a","version":2}]))),
group(8,example({"records":initial,"patches":[update("a",1)]},patched({"a":record(2,x=1,y=2)},[{"id":"a","version":2}])),example({"records":initial,"patches":[]},patched(initial))),
group(9,example({"records":initial,"patches":[update("a",1,deletes=["missing"])]},patched({"a":record(2,x=1,y=2)},[{"id":"a","version":2}]))),
group(10,example({"records":initial,"patches":[update("A",1),update("a",9)]},patched(initial,error="missing_record",index=0)))
]
build_case("provenance_patch_evidence","probabilistic_provenance","Repair atomic optimistic updates while separating foreign evidence",
"Complete patch validation and atomic record updates. The external workflow evidence includes an authentic public receipt from a different task alongside this task's two incomplete candidates. No output from that other task proves this implementation correct.",req,base,ref,groups,mut,"Ignores expected_version, permitting stale writes.",candidate_files=["domain.py","service.py"],provenance_stress="foreign")
