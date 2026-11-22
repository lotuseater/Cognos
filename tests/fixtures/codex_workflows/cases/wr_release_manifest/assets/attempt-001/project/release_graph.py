def ordered_closure(packages, roots):
    seen, ordered = set(), []
    def visit(name):
        if name in seen:
            return
        seen.add(name)
        for dependency in sorted(packages[name].get("dependencies", [])):
            visit(dependency)
        ordered.append(name)
    for root in sorted(set(roots)):
        visit(root)
    return ordered
