def manifest(packages, ordered):
    return [{"name": name, "version": packages[name]["version"]} for name in ordered]
