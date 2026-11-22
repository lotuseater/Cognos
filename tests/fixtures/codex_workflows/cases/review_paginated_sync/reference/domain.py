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
