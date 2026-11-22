def normalize(record):
    if not isinstance(record,dict):return None,"record"
    kind=record.get("kind","file")
    if kind=="dir":return None,None
    if kind!="file":return None,"symlink" if kind=="symlink" else "kind"
    path=record.get("path")
    if not isinstance(path,str) or not path:return None,"path"
    path=path.replace("\\","/")
    parts=path.split("/")
    if path.startswith("/") or ":" in path or ".." in parts:return None,"path"
    path="/".join(p for p in parts if p and p!=".")
    if not path:return None,"path"
    size=record.get("size")
    if type(size) is not int or size<0:return None,"size"
    return (path,size),None
