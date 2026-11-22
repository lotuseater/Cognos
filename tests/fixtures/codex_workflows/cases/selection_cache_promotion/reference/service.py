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
