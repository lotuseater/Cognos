import re
def segments(path,request=False):
    if not isinstance(path,str) or not path.startswith("/"):raise ValueError("path")
    if request:pass
    parts=[p for p in path.split("/") if p]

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
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*",name) or (kind=="wild" and index!=len(parts)-1):raise ValueError("route")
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
    return params
