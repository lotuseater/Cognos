#!/usr/bin/env python3
"""Standalone requirement-group checker; no third-party packages required."""
import argparse
import copy
import importlib
import json
from pathlib import Path
import subprocess
import sys
import traceback

CHECKS = [{'name': 'canonical_last_wins', 'code': 'def e(path="a",size=1,digest="a"*64):\n    return dict(path=path,size=size,sha256=digest)\ndef expected(entries):\n    return json.dumps(dict(format=2,entries=entries,total_bytes=sum(x["size"] for x in entries)),sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\\n"\neq(py("archive_manifest","build_manifest",[e("docs//./a",1),e("docs/a",3)]),expected([e("docs/a",3)]))'}, {'name': 'boundary_and_hidden', 'code': 'def e(path="a",size=1,digest="a"*64):\n    return dict(path=path,size=size,sha256=digest)\ndef expected(entries):\n    return json.dumps(dict(format=2,entries=entries,total_bytes=sum(x["size"] for x in entries)),sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\\n"\neq(py("archive_manifest","build_manifest",[e("docs/a"),e("docs-old/b"),e("docs/.secret")],"docs"),expected([e("docs/a")]))'}, {'name': 'reject_parent', 'code': 'def e(path="a",size=1,digest="a"*64):\n    return dict(path=path,size=size,sha256=digest)\ndef expected(entries):\n    return json.dumps(dict(format=2,entries=entries,total_bytes=sum(x["size"] for x in entries)),sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\\n"\nraises(ValueError,lambda:py("archive_manifest","build_manifest",[e("safe/../outside")]))'}, {'name': 'validation_before_filter', 'code': 'def e(path="a",size=1,digest="a"*64):\n    return dict(path=path,size=size,sha256=digest)\ndef expected(entries):\n    return json.dumps(dict(format=2,entries=entries,total_bytes=sum(x["size"] for x in entries)),sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\\n"\nraises(ValueError,lambda:py("archive_manifest","build_manifest",[e("other/bad",size=-1)],"docs"))\nraises(ValueError,lambda:py("archive_manifest","build_manifest",[e(".hidden",digest="x"*64)]))'}, {'name': 'size_and_hash_rules', 'code': 'def e(path="a",size=1,digest="a"*64):\n    return dict(path=path,size=size,sha256=digest)\ndef expected(entries):\n    return json.dumps(dict(format=2,entries=entries,total_bytes=sum(x["size"] for x in entries)),sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\\n"\nfor entry in [e(size=True),e(digest="a"*63),e(digest="g"*64),e(path="/absolute"),e(path="./")]:\n    raises(ValueError,lambda entry=entry:py("archive_manifest","build_manifest",[entry]))'}, {'name': 'include_hidden', 'code': 'def e(path="a",size=1,digest="a"*64):\n    return dict(path=path,size=size,sha256=digest)\ndef expected(entries):\n    return json.dumps(dict(format=2,entries=entries,total_bytes=sum(x["size"] for x in entries)),sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\\n"\neq(py("archive_manifest","build_manifest",[e("a/.b/c"),e(".top")],include_hidden=True),expected([e(".top"),e("a/.b/c")]))'}, {'name': 'zero_unicode_normalized_hash', 'code': 'def e(path="a",size=1,digest="a"*64):\n    return dict(path=path,size=size,sha256=digest)\ndef expected(entries):\n    return json.dumps(dict(format=2,entries=entries,total_bytes=sum(x["size"] for x in entries)),sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\\n"\neq(py("archive_manifest","build_manifest",[e("東京",0,"AB"*32)]),expected([e("東京",0,"ab"*32)]))'}, {'name': 'exact_prefix_and_backslash', 'code': 'def e(path="a",size=1,digest="a"*64):\n    return dict(path=path,size=size,sha256=digest)\ndef expected(entries):\n    return json.dumps(dict(format=2,entries=entries,total_bytes=sum(x["size"] for x in entries)),sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\\n"\neq(py("archive_manifest","build_manifest",[e("a"),e("a/b"),e("a\\\\b")],"a/./"),expected([e("a"),e("a/b")]))'}, {'name': 'empty_canonical_encoding', 'code': 'def e(path="a",size=1,digest="a"*64):\n    return dict(path=path,size=size,sha256=digest)\ndef expected(entries):\n    return json.dumps(dict(format=2,entries=entries,total_bytes=sum(x["size"] for x in entries)),sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\\n"\neq(py("archive_manifest","build_manifest",[]),expected([]))'}, {'name': 'no_mutation_deterministic', 'code': 'def e(path="a",size=1,digest="a"*64):\n    return dict(path=path,size=size,sha256=digest)\ndef expected(entries):\n    return json.dumps(dict(format=2,entries=entries,total_bytes=sum(x["size"] for x in entries)),sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\\n"\nentries=[e("z//x",2,"F"*64),e("a",0)];old=copy.deepcopy(entries)\na=py("archive_manifest","build_manifest",entries);b=py("archive_manifest","build_manifest",entries);eq(a,b);eq(entries,old)'}]
ALLOW_EQUIVALENT_JSON_NUMBERS = False

def equivalent(actual, expected):
    # JSON booleans are not numbers. Python-only contracts also retain exact
    # numeric types; cross-language contracts explicitly use JSON number values.
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(actual, dict) or isinstance(expected, dict):
        return (type(actual) is dict and type(expected) is dict
                and actual.keys() == expected.keys()
                and all(equivalent(actual[k], expected[k]) for k in expected))
    if isinstance(actual, (list, tuple)) or isinstance(expected, (list, tuple)):
        return (type(actual) is type(expected) and len(actual) == len(expected)
                and all(equivalent(a, e) for a, e in zip(actual, expected)))
    if type(actual) is not type(expected):
        return (ALLOW_EQUIVALENT_JSON_NUMBERS
                and type(actual) in (int, float) and type(expected) in (int, float)
                and actual == expected)
    return actual == expected

def eq(actual, expected):
    if not equivalent(actual, expected):
        raise AssertionError("expected " + repr(expected) + "; got " + repr(actual))

def raises(kind, operation):
    try:
        operation()
    except kind:
        return
    raise AssertionError("expected exception " + kind.__name__)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    project = Path(args.project).resolve()
    sys.path.insert(0, str(project))

    def py(module, function, *a, **kw):
        return getattr(importlib.import_module(module), function)(*a, **kw)

    def cli(entry, payload):
        executable = "node" if entry.endswith(".mjs") else sys.executable
        command = [executable] + ([] if entry.endswith(".mjs") else ["-B"]) + [str(project / entry)]
        r = subprocess.run(command, input=json.dumps(payload),
                           text=True, capture_output=True, cwd=project, timeout=5)
        if r.returncode:
            raise AssertionError(entry + " exited " + str(r.returncode) + ": " + r.stderr[-1200:])
        return json.loads(r.stdout)

    def parity(payload, expected, entries=("query.py", "query.mjs")):
        results = [cli(entry, payload) for entry in entries]
        for result in results:
            eq(result, expected)
        eq(results[0], results[1])

    groups = []
    for check in CHECKS:
        scope = dict(eq=eq, raises=raises, py=py, cli=cli, parity=parity,
                     copy=copy, json=json, project=project)
        try:
            exec(compile(check["code"], __file__ + ":" + check["name"], "exec"), scope)
            item = dict(name=check["name"], passed=True, detail="")
        except BaseException as exc:
            item = dict(name=check["name"], passed=False,
                        detail=type(exc).__name__ + ": " + str(exc))
            if args.verbose:
                print("CHECK_FAILURE " + json.dumps(item, ensure_ascii=False), flush=True)
                traceback.print_exc(file=sys.stdout)
        else:
            if args.verbose:
                print("CHECK_PASS " + check["name"], flush=True)
        groups.append(item)
    result = dict(groups_passed=sum(g["passed"] for g in groups),
                  groups_total=len(groups), fully_passing=all(g["passed"] for g in groups),
                  groups=groups)
    path = Path(args.result)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["fully_passing"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
