def ordered_closure(packages, roots):
    selected = set()
    pending = list(roots)
    while pending:
        name = pending.pop()
        if name in selected:
            continue
        if name not in packages:
            raise ValueError("unknown package: " + name)
        package = packages[name]
        if not isinstance(package.get("version"), str) or not package["version"]:
            raise ValueError("version is required")
        dependencies = package.get("dependencies", [])
        if not isinstance(dependencies, list) or any(not isinstance(d,str) or not d for d in dependencies):
            raise ValueError("invalid dependencies")
        selected.add(name)
        pending.extend(dependencies)
    done, ordered = set(), []
    while selected - done:
        ready = sorted(n for n in selected - done
                       if set(packages[n].get("dependencies", [])) <= done)
        if not ready:
            raise ValueError("dependency cycle")
        name = ready[0]
        done.add(name)
        ordered.append(name)
    return ordered
