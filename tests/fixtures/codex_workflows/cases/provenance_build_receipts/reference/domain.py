def parse_modules(raw):
    modules={}
    for item in raw:
        if not isinstance(item,dict) or not isinstance(item.get("name"),str) or not item["name"] or not isinstance(item.get("deps",[]),list) or any(not isinstance(x,str) or not x for x in item.get("deps",[])) or type(item.get("enabled",True)) is not bool:raise ValueError("invalid_module")
        if item["name"] in modules:raise ValueError("duplicate_module")
        modules[item["name"]]={"deps":list(dict.fromkeys(item.get("deps",[]))),"enabled":item.get("enabled",True)}
    return modules
