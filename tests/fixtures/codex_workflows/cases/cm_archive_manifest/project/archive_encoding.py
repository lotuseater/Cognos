import json
def encode(entries):
    return json.dumps(dict(format=1,entries=entries,total_bytes=sum(e["size"] for e in entries)))
