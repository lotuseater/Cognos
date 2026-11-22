from domain import migrate_one
def run(payload):
    out=[]
    for index,record in enumerate(payload.get("records",[])):
        try:out.append(migrate_one(record))
        except (ValueError,TypeError,KeyError) as exc:return {"records":out,"error":str(exc),"failed_index":index}
    return {"records":out,"error":None,"failed_index":None}
