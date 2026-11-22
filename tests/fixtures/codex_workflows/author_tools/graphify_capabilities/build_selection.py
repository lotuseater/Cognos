from framework import *

MIG_DOMAIN_REF='''
import copy
def migrate_one(record):
    if not isinstance(record,dict):raise ValueError("invalid_record")
    out=copy.deepcopy(record);version=out.get("version",1)
    if not isinstance(out.get("id"),str) or not out["id"]:raise ValueError("invalid_id")
    if type(version) is not int or version not in (1,2):raise ValueError("unsupported_version")
    if "name" in out and "display_name" in out and out["name"]!=out["display_name"]:raise ValueError("conflicting_name")
    name=out.get("display_name",out.get("name"))
    if not isinstance(name,str) or not name.strip():raise ValueError("invalid_name")
    out["display_name"]=name.strip();out.pop("name",None)
    enabled=out.get("enabled",True)
    if version==1 and isinstance(enabled,str) and enabled.lower() in ("true","false"):enabled=enabled.lower()=="true"
    if type(enabled) is not bool:raise ValueError("invalid_enabled")
    tags=out.get("tags",[])
    if not isinstance(tags,list) or any(not isinstance(x,str) for x in tags):raise ValueError("invalid_tags")
    out["tags"]=list(dict.fromkeys(x.strip().lower() for x in tags if x.strip()))
    out["enabled"]=enabled;out["version"]=2
    return out
'''
MIG_DOMAIN_BASE='''
import copy
def migrate_one(record):
    out=copy.deepcopy(record)
    if "name" in out:out["display_name"]=out.pop("name")
    out.setdefault("enabled",True);out.setdefault("tags",[]);out["version"]=2
    return out
'''
MIG_SERVICE_REF='''
import copy
from domain import migrate_one
def run(payload):
    original=copy.deepcopy(payload.get("records",[]));migrated=[];seen=set()
    for index,record in enumerate(original):
        try:
            value=migrate_one(record)
            if value["id"] in seen:raise ValueError("duplicate_id")
        except (ValueError,TypeError,KeyError) as exc:
            return {"records":original,"error":str(exc),"failed_index":index}
        seen.add(value["id"]);migrated.append(value)
    return {"records":migrated,"error":None,"failed_index":None}
'''
MIG_SERVICE_BASE='''
from domain import migrate_one
def run(payload):
    out=[]
    for index,record in enumerate(payload.get("records",[])):
        try:out.append(migrate_one(record))
        except (ValueError,TypeError,KeyError) as exc:return {"records":out,"error":str(exc),"failed_index":index}
    return {"records":out,"error":None,"failed_index":None}
'''
base={"main.py":PY_ENTRY,"domain.py":MIG_DOMAIN_BASE,"service.py":MIG_SERVICE_BASE};ref={"main.py":PY_ENTRY,"domain.py":MIG_DOMAIN_REF,"service.py":MIG_SERVICE_REF};mut=dict(ref);mut["service.py"]=MIG_SERVICE_REF.replace('"records":original,"error":str(exc)','"records":migrated,"error":str(exc)')
def migrated(rows,error=None,index=None):return {"records":rows,"error":error,"failed_index":index}
def v2(id,name,**extra):return {"id":id,"display_name":name,"version":2,"enabled":True,"tags":[],**extra}
req=[
"Input records is a list. Migrate each record from version1 (default) to version2: rename name to display_name, trim surrounding display-name whitespace, set version2, default enabled=true and tags=[]. Output records, error and failed_index; successful batch has error/failed_index null.",
"For version1 only, enabled strings true/false are converted case-insensitively to booleans. Tags must be a list of strings; strip/lower them, drop whitespace-only tags, and deduplicate in first-seen order.",
"The batch is atomic: any invalid record returns all original input records unchanged, its zero-based failed_index and its error code. No migrated prefix is returned or committed.",
"If both name and display_name occur and their original values differ, return conflicting_name. Equal values are accepted, then name is removed.",
"Version2 inputs are accepted idempotently under the same canonical name/tag/default rules, but their enabled value must already be an exact boolean. A second migration of a canonical result yields the same records.",
"Duplicate ids within the batch return duplicate_id at the second occurrence and roll back the whole batch, even if those records are otherwise identical.",
"Preserve unknown fields and nested JSON values without mutation. Only name/display_name, version, enabled and tags are transformed; preserve input record order.",
"Each record must be a dictionary (invalid_record), id a nonempty string (invalid_id), version an exact integer1or2 (unsupported_version), name a nonempty trimmed string (invalid_name), and enabled an exact boolean after version1 conversion (invalid_enabled). Validate in that order, with conflicting_name checked before name validity.",
"Invalid tags, including non-list or any non-string element, return invalid_tags. Empty/whitespace string tag elements are dropped, not errors. Validation failure cannot consume an id for a later operation because the whole batch fails.",
"An empty batch succeeds with empty records. Stop on the first invalid record and report that index/code, never a later error."
]
bad=[{"id":"a","name":"A"},{"id":"b","name":""}]
groups=[
group(1,example({"records":[{"id":"a","name":" A "}]},migrated([v2("a","A")]))),
group(2,example({"records":[{"id":"a","name":"A","enabled":"FALSE","tags":[" X ","x","Y"," "]}]},migrated([v2("a","A",enabled=False,tags=["x","y"])]))),
group(3,example({"records":bad},migrated(bad,"invalid_name",1))),
group(4,example({"records":[{"id":"a","name":"A","display_name":"B"}]},migrated([{"id":"a","name":"A","display_name":"B"}],"conflicting_name",0))),
group(5,example({"records":[v2("a","A",enabled=False,tags=["x"])]},migrated([v2("a","A",enabled=False,tags=["x"])]))),
group(6,example({"records":[{"id":"a","name":"A"},{"id":"a","name":"B"}]},migrated([{"id":"a","name":"A"},{"id":"a","name":"B"}],"duplicate_id",1))),
group(7,example({"records":[{"id":"b","name":"B","extra":{"items":[1,{"x":2}]}}]},migrated([v2("b","B",extra={"items":[1,{"x":2}]})]))),
group(8,example({"records":[{"id":"a","name":"A","version":True}]},migrated([{"id":"a","name":"A","version":True}],"unsupported_version",0)),example({"records":[{"id":"a","display_name":"A","version":2,"enabled":"true"}]},migrated([{"id":"a","display_name":"A","version":2,"enabled":"true"}],"invalid_enabled",0))),
group(9,example({"records":[{"id":"a","name":"A","tags":["x",1]}]},migrated([{"id":"a","name":"A","tags":["x",1]}],"invalid_tags",0))),
group(10,example({"records":[]},migrated([])),example({"records":[{"name":"A"},{"id":"b","name":""}]},migrated([{"name":"A"},{"id":"b","name":""}],"invalid_id",0)))
]
build_case("selection_migration_gate","probabilistic_selection","Complete an atomic record migration from competing partial patches",
"Repair the migration pipeline across record canonicalization and batch transaction handling. The workflow assets contain two incomplete candidate edits with real public-check receipts; selecting a file alone is insufficient to implement the full contract.",req,base,ref,groups,mut,"Returns the transformed prefix on failure instead of the original atomic batch.",candidate_files=["domain.py","service.py"])

CACHE_DOMAIN_REF='''
def identity(tenant,key):
    if not isinstance(tenant,str) or not tenant.strip() or not isinstance(key,str) or not key:raise ValueError("invalid")
    return tenant.strip().lower(),key
def integer(value):
    if type(value) is not int or not 0<=value<=1000000:raise ValueError("invalid")
    return value
'''
CACHE_DOMAIN_BASE='''
def identity(tenant,key):
    return str(tenant),str(key)
def integer(value):
    return int(value)
'''
CACHE_SERVICE_REF='''
from collections import OrderedDict
from domain import identity,integer
def run(payload):
    capacity=integer(payload.get("capacity",2));cache=OrderedDict();results=[]
    def purge(now):
        for key in list(cache):
            if now>=cache[key]["expires"]:del cache[key]
    def trim():
        while len(cache)>capacity:cache.popitem(last=False)
    for op in payload.get("ops",[]):
        try:
            if not isinstance(op,list) or not op:raise ValueError("invalid")
            if op[0]=="put" and len(op)==6:
                _,tenant,key,value,ttl,now=op;key=identity(tenant,key);ttl=integer(ttl);now=integer(now)
                purge(now);cache.pop(key,None)
                if ttl>0 and capacity>0:cache[key]={"value":value,"expires":now+ttl};trim()
                results.append("STORED")
            elif op[0]=="get" and len(op)==4:
                key=identity(op[1],op[2]);now=integer(op[3]);purge(now)
                if key not in cache:results.append({"hit":False})
                else:
                    value=cache[key]["value"];cache.move_to_end(key);results.append({"hit":True,"value":value})
            elif op[0]=="delete" and len(op)==3:
                key=identity(op[1],op[2]);results.append("DELETED" if cache.pop(key,None) is not None else "MISSING")
            elif op[0]=="resize" and len(op)==3:
                size=integer(op[1]);now=integer(op[2]);purge(now);capacity=size;trim();results.append("RESIZED")
            elif op[0]=="keys" and len(op)==2:
                now=integer(op[1]);purge(now);results.append([list(key) for key in cache])
            else:raise ValueError("invalid")
        except (ValueError,TypeError):results.append("INVALID")
    return {"results":results}
'''
CACHE_SERVICE_BASE=CACHE_SERVICE_REF.replace('now>=cache[key]["expires"]','now>cache[key]["expires"]').replace('cache.move_to_end(key);','').replace('if ttl>0 and capacity>0:','if capacity>0:')
base={"main.py":PY_ENTRY,"domain.py":CACHE_DOMAIN_BASE,"service.py":CACHE_SERVICE_BASE};ref={"main.py":PY_ENTRY,"domain.py":CACHE_DOMAIN_REF,"service.py":CACHE_SERVICE_REF};mut=dict(ref);mut["service.py"]=CACHE_SERVICE_REF.replace('cache.move_to_end(key);','')
def cr(*r):return {"results":list(r)}
miss={"hit":False}
def hit(x):return {"hit":True,"value":x}
req=[
"The JSON API accepts an initially valid capacity (exact integer in [0,1000000], default2) and ops. put,tenant,key,value,ttl,now returns STORED; get,tenant,key,now returns {hit:true,value:...} or {hit:false}. A value expires when now>=insert_time+ttl, including equality.",
"Tenant identity is stripped and lowercased; key is an exact nonempty string and is not stripped/case-folded. Cache identity is the pair, so different tenants never share values.",
"Evict the least recently used entry when capacity is exceeded. Successful gets and puts make their entry most recently used; misses do not. keys,now returns [tenant,key] pairs in LRU-to-MRU order.",
"Overwriting an existing identity replaces value/expiry and moves it to MRU without consuming an extra slot. The new TTL starts at that put's now.",
"TTL zero removes an existing identity and stores nothing, while returning STORED. It cannot occupy capacity or survive into a later lookup.",
"Null JSON values are valid cached values and must be distinguishable from a miss.",
"resize,capacity,now purges expired entries, changes capacity, evicts oldest entries until within the limit, and returns RESIZED. delete,tenant,key returns DELETED or MISSING and does not affect other entries.",
"Capacity, TTL and times must have exact integer type in [0,1000000]; booleans, floats, strings and negatives are invalid. Tenant must be a nonempty-after-strip string and key a nonempty string. Invalid operations return INVALID before purging/mutating state. Unknown/malformed operations also return INVALID.",
"Before every valid time-bearing operation, purge all expired entries; expired entries must not force eviction of still-live entries. Supplied time values in a scenario are nondecreasing; no real clock is used.",
"Capacity zero is valid: puts are acknowledged but retain nothing, gets miss and keys is empty. Later resizing upward permits storage again."
]
groups=[
group(1,example({"ops":[["put","t","a",1,5,0],["get","t","a",4],["get","t","a",5]]},cr("STORED",hit(1),miss))),
group(2,example({"ops":[["put"," Team ","x",7,10,0],["get","team","x",0],["get","other","x",0]]},cr("STORED",hit(7),miss))),
group(3,example({"capacity":2,"ops":[["put","t","a",1,10,0],["put","t","b",2,10,0],["get","t","a",0],["put","t","c",3,10,0],["keys",0],["get","t","b",0]]},cr("STORED","STORED",hit(1),"STORED",[["t","a"],["t","c"]],miss))),
group(4,example({"ops":[["put","t","a",1,2,0],["put","t","a",2,5,1],["get","t","a",3],["keys",3]]},cr("STORED","STORED",hit(2),[["t","a"]]))),
group(5,example({"ops":[["put","t","a",1,9,0],["put","t","a",2,0,1],["keys",1],["get","t","a",1]]},cr("STORED","STORED",[],miss))),
group(6,example({"ops":[["put","t","a",None,5,0],["get","t","a",1]]},cr("STORED",hit(None)))),
group(7,example({"ops":[["put","t","a",1,10,0],["put","t","b",2,10,0],["resize",1,0],["keys",0],["delete","t","b"],["delete","t","b"]]},cr("STORED","STORED","RESIZED",[["t","b"]],"DELETED","MISSING"))),
group(8,example({"ops":[["put","t","a",1,10,0],["put","t","b",2,True,0],["resize","0",0],["get","t","a",-1],["keys",0]]},cr("STORED","INVALID","INVALID","INVALID",[["t","a"]]))),
group(9,example({"capacity":2,"ops":[["put","t","old",1,1,0],["put","t","live",2,10,0],["put","t","new",3,10,1],["keys",1]]},cr("STORED","STORED","STORED",[["t","live"],["t","new"]]))),
group(10,example({"capacity":0,"ops":[["put","t","a",1,10,0],["get","t","a",0],["keys",0],["resize",1,0],["put","t","a",2,10,0],["get","t","a",0]]},cr("STORED",miss,[],"RESIZED","STORED",hit(2))))
]
build_case("selection_cache_promotion","probabilistic_selection","Repair tenant-aware TTL/LRU cache behavior",
"Complete the cache's validation and state-transition behavior using the shared candidate artifacts as optional evidence. The application is an ordinary in-memory cache; experimental candidate selection remains outside its code.",req,base,ref,groups,mut,"Leaves hit recency unchanged, turning the cache into FIFO for reads.",candidate_files=["domain.py","service.py"])

ROUTER_DOMAIN_REF='''
import re
def segments(path,request=False):
    if not isinstance(path,str) or not path.startswith("/"):raise ValueError("path")
    if request:path=path.split("?",1)[0]
    parts=[p for p in path.split("/") if p]
    if any(p in (".","..") for p in parts):raise ValueError("path")
    return parts
def compile_route(route):
    if not isinstance(route,dict) or not isinstance(route.get("method"),str) or not route["method"] or not isinstance(route.get("handler"),str):raise ValueError("route")
    parts=segments(route.get("path"));names=set();tokens=[];literal=wild=params=0
    for index,part in enumerate(parts):
        if part.startswith("{") and part.endswith("}"):kind="param";name=part[1:-1];params+=1
        elif part.startswith("*"):kind="wild";name=part[1:];wild+=1
        else:
            if "{" in part or "}" in part or "*" in part:raise ValueError("route")
            tokens.append(("literal",part));literal+=1;continue
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*",name) or name in names or (kind=="wild" and index!=len(parts)-1):raise ValueError("route")
        names.add(name);tokens.append((kind,name))
    return {"method":route["method"].upper(),"handler":route["handler"],"tokens":tokens,"rank":(literal,-wild,-params)}
def match(route,parts):
    params={};i=0
    for kind,value in route["tokens"]:
        if kind=="wild":params[value]="/".join(parts[i:]);return params
        if i>=len(parts):return None
        if kind=="literal" and parts[i]!=value:return None
        if kind=="param":params[value]=parts[i]
        i+=1
    return params if i==len(parts) else None
'''
ROUTER_DOMAIN_BASE=ROUTER_DOMAIN_REF.replace('if request:path=path.split("?",1)[0]','if request:pass').replace('if any(p in (".","..") for p in parts):raise ValueError("path")','').replace(' or name in names','').replace('return params if i==len(parts) else None','return params')
ROUTER_SERVICE_REF='''
from domain import compile_route,segments,match
def run(payload):
    try:routes=[compile_route(r) for r in payload.get("routes",[])]
    except (ValueError,TypeError):return {"error":"invalid_routes","responses":[]}
    responses=[]
    for request in payload.get("requests",[]):
        try:
            method=request.get("method")
            if not isinstance(method,str) or not method:raise ValueError("request")
            method=method.upper();parts=segments(request.get("path"),True)
        except (ValueError,TypeError,AttributeError):responses.append({"status":400});continue
        matches=[(r,match(r,parts)) for r in routes];matches=[(r,p) for r,p in matches if p is not None]
        eligible=[(r,p) for r,p in matches if r["method"]==method]
        if method=="HEAD" and not eligible:eligible=[(r,p) for r,p in matches if r["method"]=="GET"]
        if eligible:
            route,params=max(eligible,key=lambda rp:rp[0]["rank"]);responses.append({"status":200,"handler":route["handler"],"params":params})
        elif matches:
            allow={r["method"] for r,p in matches}
            if "GET" in allow:allow.add("HEAD")
            responses.append({"status":405,"allow":sorted(allow)})
        else:responses.append({"status":404})
    return {"error":None,"responses":responses}
'''
ROUTER_SERVICE_BASE=ROUTER_SERVICE_REF.replace('if method=="HEAD" and not eligible:eligible=[(r,p) for r,p in matches if r["method"]=="GET"]','').replace('route,params=max(eligible,key=lambda rp:rp[0]["rank"])','route,params=eligible[0]')
base={"main.py":PY_ENTRY,"domain.py":ROUTER_DOMAIN_BASE,"service.py":ROUTER_SERVICE_BASE};ref={"main.py":PY_ENTRY,"domain.py":ROUTER_DOMAIN_REF,"service.py":ROUTER_SERVICE_REF};mut=dict(ref);mut["service.py"]=ROUTER_SERVICE_REF.replace('if "GET" in allow:allow.add("HEAD")','')
def route(path,handler,method="GET"):return {"path":path,"handler":handler,"method":method}
def request(path,method="GET"):return {"path":path,"method":method}
def ok(handler,**params):return {"status":200,"handler":handler,"params":params}
def routed(*responses):return {"error":None,"responses":list(responses)}
req=[
"Input contains route dictionaries(method,path,handler) and request dictionaries(method,path). Support literal path segments and named single-segment parameters {name}. Successful responses are {status:200,handler,params}; unmatched paths return {status:404}. Return {error:null,responses:[...]} normally.",
"Among routes matching both path and method, prefer more literal segments, then fewer wildcard segments, then fewer parameter segments. Exact ties use registration order. Parameter names bind exactly one nonempty segment.",
"Methods compare case-insensitively. HEAD uses an explicit matching HEAD route when present; otherwise falls back to matching GET routes. Its successful response shape is unchanged.",
"Routes match full segment sequences, never mere string/segment prefixes. A route /a does not match /a/b or /ab.",
"For request matching only, discard the query suffix starting at ?. Ignore repeated and trailing slashes on patterns and requests; / is the empty segment sequence.",
"Final named wildcard *name matches zero or more remaining segments joined by /. It may occur only at the end. A parameter route outranks an otherwise-equivalent wildcard route.",
"If a path matches routes but no eligible method, return status405 and a sorted unique allow list. GET implies HEAD in that list. Path matches for other methods must not suppress an eligible less-specific route.",
"Route method must be a nonempty string and handler a string. Parameter/wildcard names follow [A-Za-z_][A-Za-z0-9_]* and cannot repeat in one route; malformed brace/star syntax is invalid. Any invalid route makes the entire input {error:invalid_routes,responses:[]} before requests are handled.",
"Rank only within the eligible method set. A literal GET route and parameter POST route can both match one request path; POST must select its eligible parameter route rather than return405.",
"Request method must be a nonempty string and path an absolute slash-starting string without dot or dot-dot segments. Invalid requests return status400 and later requests continue. Invalid pattern paths likewise invalidate routes. Percent decoding is outside scope."
]
groups=[
group(1,example({"routes":[route("/users/{id}","user")],"requests":[request("/users/42")]},routed(ok("user",id="42")))),
group(2,example({"routes":[route("/users/{id}","generic"),route("/users/me","self")],"requests":[request("/users/me")]},routed(ok("self")))),
group(3,example({"routes":[route("/a","get")],"requests":[request("/a","head")]},routed(ok("get")))),
group(4,example({"routes":[route("/a","a")],"requests":[request("/a/b"),request("/ab")]},routed({"status":404},{"status":404}))),
group(5,example({"routes":[route("/a/{id}/","a")],"requests":[request("//a//x/?sort=1")]},routed(ok("a",id="x")))),
group(6,example({"routes":[route("/a/*rest","wild"),route("/a/{id}","one")],"requests":[request("/a"),request("/a/x"),request("/a/x/y")]},routed(ok("wild",rest=""),ok("one",id="x"),ok("wild",rest="x/y")))),
group(7,example({"routes":[route("/a","g"),route("/a","p","POST")],"requests":[request("/a","DELETE")]},routed({"status":405,"allow":["GET","HEAD","POST"]}))),
group(8,example({"routes":[route("/{x}/{x}","bad")],"requests":[request("/a/b")]},{"error":"invalid_routes","responses":[]})),
group(9,example({"routes":[route("/a/me","get"),route("/a/{id}","post","POST")],"requests":[request("/a/me","post")]},routed(ok("post",id="me")))),
group(10,example({"routes":[route("/a","a")],"requests":[request("/a/../a"),request("a"),request("/a")]},routed({"status":400},{"status":400},ok("a"))))
]
build_case("selection_router_promotion","probabilistic_selection","Repair route matching and method dispatch from competing partial candidates",
"Fix path compilation and request dispatch together. Candidate branches and their executed public receipts are workflow evidence, not complete solutions or hidden correctness labels.",req,base,ref,groups,mut,"Omits implicit HEAD from the method-not-allowed response.",candidate_files=["domain.py","service.py"])
