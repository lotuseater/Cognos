from framework import *

DOMAIN_OUTBOX_REF='''
def valid_post(event_id, account, amount):
    def identifier(value):
        return isinstance(value,str) and bool(value) and value.strip()==value
    return identifier(event_id) and identifier(account) and type(amount) is int and 1 <= amount <= 1000000
'''
DOMAIN_OUTBOX_BASE='''
def valid_post(event_id, account, amount):
    return bool(event_id) and bool(account) and isinstance(amount,(int,float))
'''
SERVICE_OUTBOX_REF='''
from domain import valid_post
def run(payload):
    balances={};events={};results=[]
    for op in payload.get("ops",[]):
        if not isinstance(op,list) or not op:
            results.append("INVALID");continue
        if op[0]=="post" and len(op)==4:
            _,key,account,amount=op
            if not valid_post(key,account,amount):results.append("INVALID");continue
            previous=events.get(key)
            if previous is not None:
                results.append("EXISTS" if previous["account"]==account and previous["amount"]==amount else "CONFLICT");continue
            events[key]={"account":account,"amount":amount,"sent":False}
            balances[account]=balances.get(account,0)+amount;results.append("POSTED")
        elif op[0]=="ack" and len(op)==2 and isinstance(op[1],str):
            event=events.get(op[1])
            if event is None:results.append("MISSING")
            elif event["sent"]:results.append("ALREADY")
            else:event["sent"]=True;results.append("ACKED")
        elif op[0]=="balance" and len(op)==2 and isinstance(op[1],str):
            results.append(balances.get(op[1],0))
        elif op[0]=="pending" and len(op)==1:
            results.append([key for key,event in events.items() if not event["sent"]])
        else:results.append("INVALID")
    return {"results":results,"balances":balances,"pending":[key for key,event in events.items() if not event["sent"]]}
'''
SERVICE_OUTBOX_BASE=SERVICE_OUTBOX_REF.replace('''            previous=events.get(key)
            if previous is not None:
                results.append("EXISTS" if previous["account"]==account and previous["amount"]==amount else "CONFLICT");continue
''','')
base={"main.py":PY_ENTRY,"domain.py":DOMAIN_OUTBOX_BASE,"service.py":SERVICE_OUTBOX_BASE};ref={"main.py":PY_ENTRY,"domain.py":DOMAIN_OUTBOX_REF,"service.py":SERVICE_OUTBOX_REF}
mut=dict(ref);mut["service.py"]=SERVICE_OUTBOX_REF.replace('elif event["sent"]:results.append("ALREADY")','elif event["sent"]:results.append("ACKED")')
def out(results,balances,pending):return {"results":results,"balances":balances,"pending":pending}
req=[
"The JSON API consumes ops, an ordered list of command arrays. post,id,account,amount atomically credits the account and creates one unsent outbox event, returning POSTED. balance,account returns the current integer balance, or zero for an unseen account.",
"An event id is an idempotency key: replaying the same account and amount returns EXISTS and does not credit again or create another event.",
"ack,id marks an unsent event sent and returns ACKED. pending returns unsent ids in creation order. The final response is {results:[one result per op],balances:{...},pending:[...]}. Acknowledgements never alter balances.",
"Reusing an event id with a different account or amount returns CONFLICT and leaves all balances and event fields unchanged.",
"Post ids/accounts must be nonempty strings without surrounding whitespace. Amount must have exact integer type (booleans/floats excluded) in [1,1000000]. Invalid posts return INVALID without creating an account or event.",
"Acknowledging an unknown id returns MISSING; acknowledging an already-sent event returns ALREADY. Both leave state unchanged.",
"Pending order follows first successful post order and remains stable after removals; it is not lexical or recent-ack order.",
"Accounts are independent and case-sensitive; posting or acknowledging another account never changes the first balance.",
"Unknown commands, wrong argument counts and non-list/empty operations return INVALID and processing continues with later operations. Non-string ack/balance keys are invalid.",
"Replaying an identical post after acknowledgement still returns EXISTS and must not requeue the sent event or credit it again."
]
groups=[
group(1,example({"ops":[["post","e","a",3],["balance","a"],["balance","b"]]},out(["POSTED",3,0],{"a":3},["e"]))),
group(2,example({"ops":[["post","e","a",3],["post","e","a",3]]},out(["POSTED","EXISTS"],{"a":3},["e"]))),
group(3,example({"ops":[["post","e","a",3],["ack","e"],["pending"]]},out(["POSTED","ACKED",[]],{"a":3},[]))),
group(4,example({"ops":[["post","e","a",3],["post","e","b",3],["post","e","a",4]]},out(["POSTED","CONFLICT","CONFLICT"],{"a":3},["e"]))),
group(5,example({"ops":[["post"," e","a",1],["post","e","a",True],["post","f","a",1.0],["post","g","a",0],["post","h","a",1000001]]},out(["INVALID"]*5,{},[]))),
group(6,example({"ops":[["ack","missing"],["post","e","a",2],["ack","e"],["ack","e"]]},out(["MISSING","POSTED","ACKED","ALREADY"],{"a":2},[]))),
group(7,example({"ops":[["post","z","a",1],["post","b","a",1],["post","a","a",1],["ack","b"],["pending"]]},out(["POSTED","POSTED","POSTED","ACKED",["z","a"]],{"a":3},["z","a"]))),
group(8,example({"ops":[["post","x","A",2],["post","y","a",4],["ack","y"],["balance","A"]]},out(["POSTED","POSTED","ACKED",2],{"A":2,"a":4},["x"]))),
group(9,example({"ops":[None,[],["unknown"],["post","short"],["ack",{}],["balance",5],["post","e","a",1]]},out(["INVALID"]*6+["POSTED"],{"a":1},["e"]))),
group(10,example({"ops":[["post","e","a",3],["ack","e"],["post","e","a",3],["pending"]]},out(["POSTED","ACKED","EXISTS",[]],{"a":3},[])))
]
build_case("review_event_outbox","cognos_independent_review","Make account credit and outbox replay consistent",
"Repair the in-memory account/outbox service across domain validation and event-state handling. This is an ordinary transactional application requirement; the experimental review policy is outside production code.",req,base,ref,groups,mut,"Treats repeat acknowledgement as a new ACKED transition instead of ALREADY.")

DOMAIN_MANIFEST_REF='''
def normalize(record):
    if not isinstance(record,dict):return None,"record"
    kind=record.get("kind","file")
    if kind=="dir":return None,None
    if kind!="file":return None,"symlink" if kind=="symlink" else "kind"
    path=record.get("path")
    if not isinstance(path,str) or not path:return None,"path"
    path=path.replace("\\\\","/")
    parts=path.split("/")
    if path.startswith("/") or ":" in path or ".." in parts:return None,"path"
    path="/".join(p for p in parts if p and p!=".")
    if not path:return None,"path"
    size=record.get("size")
    if type(size) is not int or size<0:return None,"size"
    return (path,size),None
'''
DOMAIN_MANIFEST_BASE='''
def normalize(record):
    if not isinstance(record,dict):return None,"record"
    if record.get("kind")=="dir":return None,None
    return (record.get("path",""),record.get("size",0)),None
'''
SERVICE_MANIFEST_REF='''
from domain import normalize
def run(payload):
    suffixes=payload.get("suffixes",[".py",".json"]);budget=payload.get("max_bytes",100)
    candidates={};rejected=[]
    for i,record in enumerate(payload.get("files",[])):
        item,error=normalize(record)
        if error:rejected.append([i,error]);continue
        if item is None:continue
        path,size=item
        if not any(path.endswith(s) for s in suffixes):continue
        if path in candidates:
            if candidates[path]!=size:rejected.append([i,"conflict"])
            continue
        candidates[path]=size
    selected=[];omitted=[];used=0
    for path,size in sorted(candidates.items()):
        if used+size<=budget:selected.append(path);used+=size
        else:omitted.append(path)
    return {"files":selected,"bytes":used,"rejected":rejected,"omitted":omitted}
'''
SERVICE_MANIFEST_BASE=SERVICE_MANIFEST_REF.replace('''        if path in candidates:
            if candidates[path]!=size:rejected.append([i,"conflict"])
            continue
''','').replace('for path,size in sorted(candidates.items()):','for path,size in candidates.items():')
base={"main.py":PY_ENTRY,"domain.py":DOMAIN_MANIFEST_BASE,"service.py":SERVICE_MANIFEST_BASE};ref={"main.py":PY_ENTRY,"domain.py":DOMAIN_MANIFEST_REF,"service.py":SERVICE_MANIFEST_REF}
mut=dict(ref);mut["service.py"]=SERVICE_MANIFEST_REF.replace('if used+size<=budget:','if used+size<budget:')
def manifest(files,bytes,rejected=None,omitted=None):return {"files":files,"bytes":bytes,"rejected":rejected or [],"omitted":omitted or []}
req=[
"Input has files (records with path,size,optional kind), optional suffixes (default [.py,.json]) and max_bytes (default100). Normalize file paths by replacing backslashes with slashes and removing empty/dot components. Output files contains canonical names, with bytes equal to their total size.",
"Only paths ending with one of the supplied suffix strings are candidates; matching is case-sensitive. Unsupported suffixes are silently skipped, not rejected.",
"Choose candidates in lexical canonical-path order under the aggregate max_bytes budget, including equality. A candidate that does not fit is listed in omitted; continue trying later candidates. Output files and omitted retain that sorted traversal order. Budget is a nonnegative integer.",
"Reject absolute paths, any colon, any .. component (even if lexical normalization would stay inside root), empty/non-string paths, and paths becoming empty. Rejected entries are [original_input_index,path] with literal reason path.",
"Canonical duplicates with equal sizes count once and use their first record; their bytes must not be charged twice.",
"A later canonical duplicate with a different size adds [index,conflict] to rejected and does not overwrite the first size.",
"Size must have exact integer type and be nonnegative; booleans, floats and missing size are rejected as size. Non-dictionary input records are rejected as record. Rejection order follows input order.",
"kind defaults to file. dir records are silently skipped before path/size validation. symlink records are rejected as symlink, and any other kind as kind.",
"Selection is independent of input order for distinct valid file paths, because sorting precedes aggregate budgeting. Preserve case distinctions between names.",
"Zero-byte files are valid, can fit a zero budget and still appear in files. Oversized earlier candidates must not prevent later zero-byte/small candidates from being selected."
]
groups=[
group(1,example({"files":[{"path":"./src\\a.py","size":3}]},manifest(["src/a.py"],3))),
group(2,example({"files":[{"path":"a.PY","size":1},{"path":"b.txt","size":2},{"path":"c.json","size":4}]},manifest(["c.json"],4))),
group(3,example({"files":[{"path":"b.py","size":2},{"path":"a.py","size":4},{"path":"c.py","size":1}],"max_bytes":5},manifest(["a.py","c.py"],5,omitted=["b.py"]))),
group(4,example({"files":[{"path":"/a.py","size":1},{"path":"x/../a.py","size":1},{"path":"C:a.py","size":1},{"path":".","size":1}]},manifest([],0,[[0,"path"],[1,"path"],[2,"path"],[3,"path"]]))),
group(5,example({"files":[{"path":"a.py","size":3},{"path":"./a.py","size":3}],"max_bytes":3},manifest(["a.py"],3))),
group(6,example({"files":[{"path":"a.py","size":3},{"path":"./a.py","size":1}]},manifest(["a.py"],3,[[1,"conflict"]]))),
group(7,example({"files":[None,{"path":"a.py","size":True},{"path":"b.py","size":1.0},{"path":"c.py"},{"path":"d.py","size":-1}]},manifest([],0,[[0,"record"],[1,"size"],[2,"size"],[3,"size"],[4,"size"]]))),
group(8,example({"files":[{"kind":"dir"},{"kind":"symlink","path":"a.py","size":1},{"kind":"device","path":"b.py","size":1}]},manifest([],0,[[1,"symlink"],[2,"kind"]]))),
group(9,example({"files":[{"path":"b.py","size":4},{"path":"A.py","size":2},{"path":"a.py","size":2}],"max_bytes":4},manifest(["A.py","a.py"],4,omitted=["b.py"]))),
group(10,example({"files":[{"path":"a.py","size":9},{"path":"b.py","size":0}],"max_bytes":0},manifest(["b.py"],0,omitted=["a.py"])))
]
build_case("review_workspace_manifest","cognos_independent_review","Build a deterministic bounded workspace manifest",
"Repair manifest normalization and selection across the domain and service modules. Inputs are simulated file metadata; the program must not read those paths from disk.",req,base,ref,groups,mut,"Uses a strict budget inequality, rejecting exact-budget and zero-byte fits.")

DOMAIN_SYNC_REF='''
def parse_item(item):
    if not isinstance(item,dict):raise ValueError("invalid")
    key=item.get("id");version=item.get("version")
    if not isinstance(key,str) or not key or type(version) is not int or version<0:raise ValueError("invalid")
    deleted=item.get("deleted",False)
    if type(deleted) is not bool:raise ValueError("invalid")
    if not deleted and "value" not in item:raise ValueError("invalid")
    return key,{"version":version,"deleted":deleted,"value":None if deleted else item["value"]}
def apply_page(state,items):
    if not isinstance(items,list):return None,"invalid_page"
    candidate=dict(state)
    for raw in items:
        try:key,value=parse_item(raw)
        except ValueError:return None,"invalid_page"
        old=candidate.get(key)
        if old is None or value["version"]>old["version"]:candidate[key]=value
        elif value["version"]==old["version"] and value!=old:return None,"conflict"
    return candidate,None
'''
DOMAIN_SYNC_BASE='''
def parse_item(item):
    return item["id"],{"version":item["version"],"deleted":item.get("deleted",False),"value":item.get("value")}
def apply_page(state,items):
    candidate=dict(state)
    for raw in items:
        key,value=parse_item(raw);candidate[key]=value
    return candidate,None
'''
SERVICE_SYNC_REF='''
from domain import apply_page
def run(payload):
    pages=payload.get("pages",[]);index={}
    if not isinstance(pages,list):return {"rows":[],"visited":[],"error":"invalid_page"}
    for page in pages:
        if not isinstance(page,dict):return {"rows":[],"visited":[],"error":"invalid_page"}
        cursor=page.get("cursor")
        if cursor is not None and not isinstance(cursor,str):return {"rows":[],"visited":[],"error":"invalid_page"}
        if cursor in index:return {"rows":[],"visited":[],"error":"duplicate_cursor"}
        index[cursor]=page
    state={};visited=[];seen=set();cursor=payload.get("start")
    while True:
        if cursor in seen:return finish(state,visited,"cycle")
        if cursor not in index:return finish(state,visited,"missing")
        page=index[cursor];nxt=page.get("next")
        if nxt is not None and not isinstance(nxt,str):return finish(state,visited,"invalid_page")
        candidate,error=apply_page(state,page.get("items"))
        if error:return finish(state,visited,error)
        state=candidate;visited.append(cursor);seen.add(cursor)
        if nxt is None:return finish(state,visited,None)
        cursor=nxt
def finish(state,visited,error):
    rows=[{"id":key,"version":value["version"],"value":value["value"]} for key,value in sorted(state.items()) if not value["deleted"]]
    return {"rows":rows,"visited":visited,"error":error}
'''
SERVICE_SYNC_BASE=SERVICE_SYNC_REF.replace('if cursor in seen:return finish(state,visited,"cycle")','if cursor in seen:return finish(state,visited,None)').replace('if cursor in index:return {"rows":[],"visited":[],"error":"duplicate_cursor"}','')
base={"main.py":PY_ENTRY,"domain.py":DOMAIN_SYNC_BASE,"service.py":SERVICE_SYNC_BASE};ref={"main.py":PY_ENTRY,"domain.py":DOMAIN_SYNC_REF,"service.py":SERVICE_SYNC_REF}
mut=dict(ref);mut["domain.py"]=DOMAIN_SYNC_REF.replace('value["version"]>old["version"]','value["version"]>=old["version"]')
def sync(rows,visited,error=None):return {"rows":rows,"visited":visited,"error":error}
def item(i,v,value="x",**kw):return {"id":i,"version":v,"value":value,**kw}
def page(cursor,nxt,items):return {"cursor":cursor,"next":nxt,"items":items}
req=[
"Follow pages by cursor starting at input.start (default null), not array order. Each page has cursor,next,items; next null ends successfully. Output rows sorted by id, visited as successfully committed cursor values in traversal order, and error null on success.",
"For each id, retain the highest version reached. A strictly newer item replaces the previous value. Nondeleted output rows contain exactly id,version,value.",
"A deleted=true item is a versioned tombstone and is excluded from output rows; it still prevents an older later value from resurrecting the id. Deleted items need no value.",
"Older items are ignored. Equal-version identical items are idempotent and leave state unchanged.",
"Equal-version different content, including value or deletion status, is conflict. Apply each page atomically: on conflict keep all earlier pages and none of the offending page; do not append its cursor to visited.",
"Items must be dictionaries with a nonempty string id, exact nonnegative integer version (booleans excluded), optional exact-boolean deleted, and a value when not deleted. items must be a list. An invalid item/page returns invalid_page with no partial page commit. Cursor/next must be null or strings.",
"Revisiting a successfully committed cursor stops with error cycle; do not apply that page again. Previously committed state and visited are preserved.",
"A requested cursor absent from the page index stops with error missing, preserving all earlier committed pages and visited. Empty pages with next links are valid.",
"An explicit start cursor may select a suffix; unvisited pages do not contribute records. Initial missing cursor returns empty rows/visited and missing.",
"Duplicate page cursor definitions invalidate the entire input before any page is processed, returning empty rows/visited and duplicate_cursor. Null is a real cursor identity for this check."
]
groups=[
group(1,example({"pages":[page("b",None,[item("z",1)]),page(None,"b",[item("a",1)])]},sync([item("a",1),item("z",1)],[None,"b"]))),
group(2,example({"pages":[page(None,"b",[item("a",1,"old")]),page("b",None,[item("a",2,"new")])]},sync([item("a",2,"new")],[None,"b"]))),
group(3,example({"pages":[page(None,"b",[item("a",2)]),page("b","c",[{"id":"a","version":3,"deleted":True}]),page("c",None,[item("a",1,"old")])]},sync([],[None,"b","c"]))),
group(4,example({"pages":[page(None,"b",[item("a",3,"kept")]),page("b",None,[item("a",1,"old"),item("a",3,"kept")])]},sync([item("a",3,"kept")],[None,"b"]))),
group(5,example({"pages":[page(None,"b",[item("a",1,"old")]),page("b",None,[item("b",1),item("a",1,"different")])]},sync([item("a",1,"old")],[None],"conflict"))),
group(6,example({"pages":[page(None,"b",[item("a",1)]),page("b",None,[item("b",2),item("c",True)])]},sync([item("a",1)],[None],"invalid_page"))),
group(7,example({"pages":[page(None,"b",[item("a",1)]),page("b","b",[])]},sync([item("a",1)],[None,"b"],"cycle"))),
group(8,example({"pages":[page(None,"absent",[])]},sync([],[None],"missing"))),
group(9,example({"start":"b","pages":[page(None,"b",[item("a",1)]),page("b",None,[item("b",1)])]},sync([item("b",1)],["b"]))),
group(10,example({"pages":[page(None,None,[item("a",1)]),page(None,None,[item("b",2)])]},sync([],[],"duplicate_cursor")))
]
build_case("review_paginated_sync","cognos_independent_review","Commit versioned sync pages without partial updates",
"Repair a paginated sync adapter whose domain merge and traversal logic must agree. This is an in-memory replay of remote pages, with no network calls.",req,base,ref,groups,mut,"Treats equal versions as unconditional replacements, masking conflicting records.")
