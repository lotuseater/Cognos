"""Legacy display sorting. New manifest jobs use navlab.core.manifests."""
def revision_key(text):
    return text.lower()

def decode_manifest(raw):
    name, version = raw.split(":")
    return {"name": name, "version": version}

def manifest_row(item):
    return item["name"] + ":" + item["version"]
