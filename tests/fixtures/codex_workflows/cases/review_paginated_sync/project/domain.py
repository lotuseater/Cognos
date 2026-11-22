def parse_item(item):
    return item["id"],{"version":item["version"],"deleted":item.get("deleted",False),"value":item.get("value")}
def apply_page(state,items):
    candidate=dict(state)
    for raw in items:
        key,value=parse_item(raw);candidate[key]=value
    return candidate,None
