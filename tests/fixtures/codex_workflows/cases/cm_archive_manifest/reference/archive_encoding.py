import json
def encode(entries):
    payload = dict(format=2, entries=entries, total_bytes=sum(e["size"] for e in entries))
    return json.dumps(payload,sort_keys=True,separators=(",",":"),ensure_ascii=False) + "\n"
