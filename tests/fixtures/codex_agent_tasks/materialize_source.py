#!/usr/bin/env python3
"""Recreate and verify the pinned partial source; never fetch a floating branch."""
from __future__ import annotations
import argparse
import hashlib
import json
import pathlib
import urllib.error
import urllib.request

HERE=pathlib.Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--destination",required=True)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--from-checkout",help="Authorized local checkout containing the exact pinned file bytes")
    group.add_argument("--public-https",action="store_true",help="Only for an already public repository; no credentials or access-control workaround")
    args=p.parse_args()
    m=json.loads((HERE/"source_manifest.json").read_text())
    dest=pathlib.Path(args.destination).resolve()
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError("Destination must be absent or empty")
    dest.mkdir(parents=True,exist_ok=True)
    rows=[]
    for row in m["files"]:
        if args.from_checkout:
            data=(pathlib.Path(args.from_checkout)/row["path"]).read_bytes()
        else:
            url=f"https://raw.githubusercontent.com/{m['repository']}/{m['commit']}/{row['path']}"
            try:
                with urllib.request.urlopen(url,timeout=45) as response:
                    data=response.read()
            except urllib.error.HTTPError as exc:
                raise RuntimeError(f"Public source fetch failed ({exc.code}); use the authorized GitHub connector or --from-checkout. No login or bypass is attempted.") from exc
        sha=hashlib.sha256(data).hexdigest()
        blob=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
        if len(data)!=row["expected_bytes"] or sha!=row["sha256"] or blob!=row["git_blob_sha"]:
            raise ValueError(f"Exact source verification failed: {row['path']}")
        target=dest/row["path"];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
        rows.append(row["path"])
    print(json.dumps({"destination":str(dest),"repository":m["repository"],"commit":m["commit"],"files_verified":len(rows),"bytes":sum(x["expected_bytes"] for x in m["files"])},indent=2))

if __name__=="__main__":
    main()
