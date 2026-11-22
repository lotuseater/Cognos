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
