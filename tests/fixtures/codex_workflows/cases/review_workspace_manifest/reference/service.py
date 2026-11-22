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
