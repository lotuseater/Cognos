import copy
def migrate_one(record):
    out=copy.deepcopy(record)
    if "name" in out:out["display_name"]=out.pop("name")
    out.setdefault("enabled",True);out.setdefault("tags",[]);out["version"]=2
    return out
