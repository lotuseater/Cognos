import copy
def parse_patch(patch):
    if not isinstance(patch,dict) or not isinstance(patch.get("id"),str) or not patch["id"] or type(patch.get("expected_version")) is not int or patch["expected_version"]<0:raise ValueError("invalid_patch")
    changes=patch.get("changes",{});deletes=patch.get("delete_fields",[])
    if not isinstance(changes,dict) or any(not isinstance(k,str) or not k for k in changes) or not isinstance(deletes,list) or any(not isinstance(k,str) or not k for k in deletes) or len(set(deletes))!=len(deletes) or set(changes)&set(deletes):raise ValueError("invalid_patch")
    return patch["id"],patch["expected_version"],copy.deepcopy(changes),list(deletes)
