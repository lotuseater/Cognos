def canonical(path, allow_empty=False):
    return path.lstrip("/")
def selected(path,prefix,include_hidden):
    return path.startswith(prefix)
