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
