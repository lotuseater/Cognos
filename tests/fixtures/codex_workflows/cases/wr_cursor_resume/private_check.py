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

CHECKS = [{'name': 'follow_two_pages', 'code': 'def fetcher(pages):\n    calls=[]\n    def fetch(cursor):\n        calls.append(cursor)\n        return pages[cursor]\n    return fetch,calls\ndef page(items, nxt=None):\n    return dict(items=items,next_cursor=nxt)\ndef result(items, nxt=None, pages=0):\n    return dict(items=items,next_cursor=nxt,pages=pages)\nfetch,calls=fetcher({"a":page([{ "id":"x"}],"b"),"b":page([{ "id":"y"}])})\neq(py("page_client","collect_pages",fetch,"a",3),result([{ "id":"x"},{ "id":"y"}],pages=2));eq(calls,["a","b"])'}, {'name': 'zero_budget', 'code': 'def fetcher(pages):\n    calls=[]\n    def fetch(cursor):\n        calls.append(cursor)\n        return pages[cursor]\n    return fetch,calls\ndef page(items, nxt=None):\n    return dict(items=items,next_cursor=nxt)\ndef result(items, nxt=None, pages=0):\n    return dict(items=items,next_cursor=nxt,pages=pages)\nfetch,calls=fetcher({});eq(py("page_client","collect_pages",fetch,"a",0),result([],"a"));eq(calls,[])'}, {'name': 'dedupe_first', 'code': 'def fetcher(pages):\n    calls=[]\n    def fetch(cursor):\n        calls.append(cursor)\n        return pages[cursor]\n    return fetch,calls\ndef page(items, nxt=None):\n    return dict(items=items,next_cursor=nxt)\ndef result(items, nxt=None, pages=0):\n    return dict(items=items,next_cursor=nxt,pages=pages)\nfetch,calls=fetcher({"a":page([dict(id="x",v=1),dict(id="x",v=2)])})\neq(py("page_client","collect_pages",fetch,"a",1),result([dict(id="x",v=1)],pages=1))'}, {'name': 'empty_cursor_is_valid', 'code': 'def fetcher(pages):\n    calls=[]\n    def fetch(cursor):\n        calls.append(cursor)\n        return pages[cursor]\n    return fetch,calls\ndef page(items, nxt=None):\n    return dict(items=items,next_cursor=nxt)\ndef result(items, nxt=None, pages=0):\n    return dict(items=items,next_cursor=nxt,pages=pages)\nfetch,calls=fetcher({"":page([dict(id="x")])});eq(py("page_client","collect_pages",fetch,"",1),result([dict(id="x")],pages=1));eq(calls,[""])'}, {'name': 'bounded_resume_cursor', 'code': 'def fetcher(pages):\n    calls=[]\n    def fetch(cursor):\n        calls.append(cursor)\n        return pages[cursor]\n    return fetch,calls\ndef page(items, nxt=None):\n    return dict(items=items,next_cursor=nxt)\ndef result(items, nxt=None, pages=0):\n    return dict(items=items,next_cursor=nxt,pages=pages)\nfetch,calls=fetcher({"a":page([],"b"),"b":page([],"c")});eq(py("page_client","collect_pages",fetch,"a",1),result([],"b",1));eq(calls,["a"])'}, {'name': 'cycle_at_budget_boundary', 'code': 'def fetcher(pages):\n    calls=[]\n    def fetch(cursor):\n        calls.append(cursor)\n        return pages[cursor]\n    return fetch,calls\ndef page(items, nxt=None):\n    return dict(items=items,next_cursor=nxt)\ndef result(items, nxt=None, pages=0):\n    return dict(items=items,next_cursor=nxt,pages=pages)\nfetch,calls=fetcher({"a":page([],"b"),"b":page([],"a")});raises(ValueError,lambda:py("page_client","collect_pages",fetch,"a",2));eq(calls,["a","b"])'}, {'name': 'invalid_limit', 'code': 'def fetcher(pages):\n    calls=[]\n    def fetch(cursor):\n        calls.append(cursor)\n        return pages[cursor]\n    return fetch,calls\ndef page(items, nxt=None):\n    return dict(items=items,next_cursor=nxt)\ndef result(items, nxt=None, pages=0):\n    return dict(items=items,next_cursor=nxt,pages=pages)\nfetch,calls=fetcher({})\nfor limit in [-1,True,1.5]:\n    raises(ValueError,lambda limit=limit:py("page_client","collect_pages",fetch,"a",limit))\neq(calls,[])'}, {'name': 'none_and_empty_pages', 'code': 'def fetcher(pages):\n    calls=[]\n    def fetch(cursor):\n        calls.append(cursor)\n        return pages[cursor]\n    return fetch,calls\ndef page(items, nxt=None):\n    return dict(items=items,next_cursor=nxt)\ndef result(items, nxt=None, pages=0):\n    return dict(items=items,next_cursor=nxt,pages=pages)\nfetch,calls=fetcher({});eq(py("page_client","collect_pages",fetch,None,10),result([]));eq(calls,[])\nfetch,calls=fetcher({"a":page([],"b"),"b":page([])});eq(py("page_client","collect_pages",fetch,"a",3),result([],pages=2))'}, {'name': 'deep_detachment', 'code': 'def fetcher(pages):\n    calls=[]\n    def fetch(cursor):\n        calls.append(cursor)\n        return pages[cursor]\n    return fetch,calls\ndef page(items, nxt=None):\n    return dict(items=items,next_cursor=nxt)\ndef result(items, nxt=None, pages=0):\n    return dict(items=items,next_cursor=nxt,pages=pages)\nsource={"a":page([dict(id="x",nested={"v":1})])};old=copy.deepcopy(source);fetch,calls=fetcher(source)\noutput=py("page_client","collect_pages",fetch,"a",1);eq(source,old);output["items"][0]["nested"]["v"]=9;eq(source,old)'}, {'name': 'fetch_error_propagates', 'code': 'def fetcher(pages):\n    calls=[]\n    def fetch(cursor):\n        calls.append(cursor)\n        return pages[cursor]\n    return fetch,calls\ndef page(items, nxt=None):\n    return dict(items=items,next_cursor=nxt)\ndef result(items, nxt=None, pages=0):\n    return dict(items=items,next_cursor=nxt,pages=pages)\ncalls=[]\ndef fetch(cursor):\n    calls.append(cursor);raise OSError("service unavailable")\nraises(OSError,lambda:py("page_client","collect_pages",fetch,"a",4));eq(calls,["a"])'}]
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
