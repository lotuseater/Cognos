import copy
import re
def version_key(value):
    if not isinstance(value,str) or not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)",value):
        raise ValueError("invalid version")
    parts=tuple(map(int,value.split(".")))
    if any(part>999999 for part in parts):
        raise ValueError("version component too large")
    return parts
def clone(body):
    return copy.deepcopy(body)
def equal_json(a,b):
    if isinstance(a,bool) or isinstance(b,bool):
        return type(a) is type(b) and a==b
    if isinstance(a,dict) or isinstance(b,dict):
        return isinstance(a,dict) and isinstance(b,dict) and a.keys()==b.keys() and all(equal_json(a[k],b[k]) for k in a)
    if isinstance(a,list) or isinstance(b,list):
        return isinstance(a,list) and isinstance(b,list) and len(a)==len(b) and all(equal_json(x,y) for x,y in zip(a,b))
    return a==b
