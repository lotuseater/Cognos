import copy
from domain import migrate_one
def run(payload):
    original=copy.deepcopy(payload.get("records",[]));migrated=[];seen=set()
    for index,record in enumerate(original):
        try:
            value=migrate_one(record)
            if value["id"] in seen:raise ValueError("duplicate_id")
        except (ValueError,TypeError,KeyError) as exc:
            return {"records":original,"error":str(exc),"failed_index":index}
        seen.add(value["id"]);migrated.append(value)
    return {"records":migrated,"error":None,"failed_index":None}
