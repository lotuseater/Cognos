from archive_paths import canonical, selected
from archive_encoding import encode
def build_manifest(entries,prefix="",include_hidden=False):
    return encode([entry for entry in entries if selected(entry["path"],prefix,include_hidden)])
