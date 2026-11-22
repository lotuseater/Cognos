import copy
from domain import parse_patch
def run(payload):
    original=copy.deepcopy(payload.get("records",{}));working=copy.deepcopy(original);results=[]
    for index,raw in enumerate(payload.get("patches",[])):
        try:
            key,expected,changes,deletes=parse_patch(raw)
            if key not in working:raise ValueError("missing_record")
            record=working[key]
            if record["version"]!=expected:raise ValueError("version_conflict")
            for field in deletes:record["data"].pop(field,None)
            record["data"].update(changes);record["version"]+=1;results.append({"id":key,"version":record["version"]})
        except (ValueError,TypeError,KeyError) as exc:
            return {"records":original,"results":[],"error":str(exc),"failed_index":index}
    return {"records":working,"results":results,"error":None,"failed_index":None}
