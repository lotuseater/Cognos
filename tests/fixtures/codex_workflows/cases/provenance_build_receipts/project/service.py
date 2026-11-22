from domain import parse_modules
def run(payload):
    try:modules=parse_modules(payload.get("modules",[]))
    except ValueError as exc:return {"order":[],"error":str(exc)}
    seen=set();order=[]
    def visit(name):
        if name not in modules:raise ValueError("unknown_module")
        if not modules[name]["enabled"]:raise ValueError("disabled_module")
        if name in seen:return
        seen.add(name)
        for dep in modules[name]["deps"]:visit(dep)
        order.append(name)
    try:
        for target in payload.get("targets",[]):visit(target)
    except ValueError as exc:return {"order":[],"error":str(exc)}
    return {"order":order,"error":None}
