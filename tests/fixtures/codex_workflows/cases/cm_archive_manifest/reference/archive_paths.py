def canonical(path, allow_empty=False):
    if not isinstance(path, str) or path.startswith("/"):
        raise ValueError("relative path required")
    parts = []
    for part in path.split("/"):
        if part == "..":
            raise ValueError("parent traversal is invalid")
        if part not in ("", "."):
            parts.append(part)
    if not parts and not allow_empty:
        raise ValueError("empty path")
    return "/".join(parts)
def selected(path, prefix, include_hidden):
    visible = include_hidden or all(not part.startswith(".") for part in path.split("/"))
    return visible and (not prefix or path == prefix or path.startswith(prefix + "/"))
