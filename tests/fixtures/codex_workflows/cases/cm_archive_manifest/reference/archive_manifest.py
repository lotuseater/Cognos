from archive_paths import canonical, selected
from archive_encoding import encode
def build_manifest(entries, prefix="", include_hidden=False):
    prefix = canonical(prefix, allow_empty=True)
    indexed = {}
    for entry in entries:
        path = canonical(entry["path"])
        size, digest = entry["size"], entry["sha256"]
        if type(size) is not int or size < 0:
            raise ValueError("invalid size")
        if not isinstance(digest,str) or len(digest) != 64 or any(c not in "0123456789abcdefABCDEF" for c in digest):
            raise ValueError("invalid sha256")
        indexed[path] = dict(path=path,size=size,sha256=digest.lower())
    return encode([indexed[path] for path in sorted(indexed) if selected(path,prefix,include_hidden)])
