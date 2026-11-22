import copy
def parse_patch(patch):
    return patch["id"],patch["expected_version"],copy.deepcopy(patch.get("changes",{})),patch.get("delete_fields",[])
