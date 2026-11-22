from registry_storage import version_key, clone, equal_json
def run_query(payload):
    registry, current, results = {}, {}, []
    for operation in payload["operations"]:
        name=operation.get("id")
        kind=operation.get("op")
        if not isinstance(name,str) or not name or kind not in ("publish","get"):
            results.append({"status":"invalid"});continue
        version=operation.get("version")
        if kind=="publish":
            try:
                key=version_key(version)
                if not isinstance(operation.get("body"),dict):
                    raise ValueError("body must be an object")
            except ValueError:
                results.append({"status":"invalid"});continue
            versions=registry.setdefault(name,{})
            if version in versions:
                status="unchanged" if equal_json(versions[version],operation["body"]) else "conflict"
            else:
                versions[version]=clone(operation["body"])
                if name not in current or key>version_key(current[name]):
                    current[name]=version
                status="created"
            results.append({"status":status})
        else:
            if version is None:
                version=current.get(name)
            else:
                try:
                    version_key(version)
                except ValueError:
                    results.append({"status":"invalid"});continue
            if version not in registry.get(name,{}):
                results.append({"status":"not_found"})
            else:
                results.append(dict(status="ok",id=name,version=version,body=clone(registry[name][version])))
    return {"results":results}
