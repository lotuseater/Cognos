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

CHECKS = [{'name': 'even_median_discrete', 'code': 'def payload(values, p=50, **request):\n    return dict(rows=[dict(group="a",value=v) for v in values],request=dict(percentile=p,**request))\ndef out(*rows):\n    return dict(groups=[dict(key=k,count=n,value=v) for k,n,v in rows])\nparity(payload([120,160]),out(("a",2,120)))'}, {'name': 'upper_quartile', 'code': 'def payload(values, p=50, **request):\n    return dict(rows=[dict(group="a",value=v) for v in values],request=dict(percentile=p,**request))\ndef out(*rows):\n    return dict(groups=[dict(key=k,count=n,value=v) for k,n,v in rows])\nparity(payload([4,1,3,2],75),out(("a",4,3)))'}, {'name': 'null_group_and_order', 'code': 'def payload(values, p=50, **request):\n    return dict(rows=[dict(group="a",value=v) for v in values],request=dict(percentile=p,**request))\ndef out(*rows):\n    return dict(groups=[dict(key=k,count=n,value=v) for k,n,v in rows])\nparity(dict(rows=[dict(group="z",value=None),dict(group="a",value=8)],request={}),out(("a",1,8),("z",0,None)))'}, {'name': 'rank_edges', 'code': 'def payload(values, p=50, **request):\n    return dict(rows=[dict(group="a",value=v) for v in values],request=dict(percentile=p,**request))\ndef out(*rows):\n    return dict(groups=[dict(key=k,count=n,value=v) for k,n,v in rows])\nparity(payload([5,2,9],25),out(("a",3,2)));parity(payload([5,2,9],100),out(("a",3,9)))'}, {'name': 'duplicates_negative_values', 'code': 'def payload(values, p=50, **request):\n    return dict(rows=[dict(group="a",value=v) for v in values],request=dict(percentile=p,**request))\ndef out(*rows):\n    return dict(groups=[dict(key=k,count=n,value=v) for k,n,v in rows])\nparity(payload([-5,-5,9,10],75),out(("a",4,9)))'}, {'name': 'filter_before_group', 'code': 'def payload(values, p=50, **request):\n    return dict(rows=[dict(group="a",value=v) for v in values],request=dict(percentile=p,**request))\ndef out(*rows):\n    return dict(groups=[dict(key=k,count=n,value=v) for k,n,v in rows])\nparity(dict(rows=[dict(group="z",value=None),dict(group="a",value=-1),dict(group="a",value=0),dict(group="a",value=5)],request=dict(minimum=0,percentile=50)),out(("a",2,0)))'}, {'name': 'empty_and_filter_all', 'code': 'def payload(values, p=50, **request):\n    return dict(rows=[dict(group="a",value=v) for v in values],request=dict(percentile=p,**request))\ndef out(*rows):\n    return dict(groups=[dict(key=k,count=n,value=v) for k,n,v in rows])\nparity(payload([]),out());parity(payload([None,-1],minimum=0),out())'}, {'name': 'invalid_request_types', 'code': 'def payload(values, p=50, **request):\n    return dict(rows=[dict(group="a",value=v) for v in values],request=dict(percentile=p,**request))\ndef out(*rows):\n    return dict(groups=[dict(key=k,count=n,value=v) for k,n,v in rows])\nfor request in [dict(percentile=True),dict(percentile=None),dict(percentile=0),dict(percentile=33),dict(minimum=True),dict(minimum="0")]:\n    parity(dict(rows=[],request=request),{"error":"invalid_request"})\nparity(payload([1,3],50.0,minimum=0.0),out(("a",2,1)))'}, {'name': 'permutation_invariance', 'code': 'def payload(values, p=50, **request):\n    return dict(rows=[dict(group="a",value=v) for v in values],request=dict(percentile=p,**request))\ndef out(*rows):\n    return dict(groups=[dict(key=k,count=n,value=v) for k,n,v in rows])\nvalues=[1,9,4,2,6];parity(payload(values,75),out(("a",5,6)));parity(payload(list(reversed(values)),75),out(("a",5,6)))'}, {'name': 'python_payload_immutable', 'code': 'def payload(values, p=50, **request):\n    return dict(rows=[dict(group="a",value=v) for v in values],request=dict(percentile=p,**request))\ndef out(*rows):\n    return dict(groups=[dict(key=k,count=n,value=v) for k,n,v in rows])\ndata=payload([4,None,2,8],minimum=0);old=copy.deepcopy(data);eq(py("engine","run_query",data),out(("a",3,4)));eq(data,old)'}]
ALLOW_EQUIVALENT_JSON_NUMBERS = True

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
