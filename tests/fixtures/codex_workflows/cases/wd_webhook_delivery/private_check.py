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

CHECKS = [{'name': 'all_2xx', 'code': 'def event(i="x"):\n    return {"id":i,"payload":{"value":1}}\ndef row(i="x", status="delivered", attempts=1, code=200):\n    return dict(id=i,status=status,attempts=attempts,http_status=code)\neq(py("delivery_queue","deliver",[event()],lambda e,a:204),[row(code=204)])'}, {'name': 'retry_429', 'code': 'def event(i="x"):\n    return {"id":i,"payload":{"value":1}}\ndef row(i="x", status="delivered", attempts=1, code=200):\n    return dict(id=i,status=status,attempts=attempts,http_status=code)\neq(py("delivery_queue","deliver",[event()],lambda e,a:429 if a<3 else 201),[row(attempts=3,code=201)])'}, {'name': 'continue_after_failure', 'code': 'def event(i="x"):\n    return {"id":i,"payload":{"value":1}}\ndef row(i="x", status="delivered", attempts=1, code=200):\n    return dict(id=i,status=status,attempts=attempts,http_status=code)\neq(py("delivery_queue","deliver",[event("a"),event("b")],lambda e,a:400 if e["id"]=="a" else 200),[row("a","failed",1,400),row("b")])'}, {'name': 'first_duplicate', 'code': 'def event(i="x"):\n    return {"id":i,"payload":{"value":1}}\ndef row(i="x", status="delivered", attempts=1, code=200):\n    return dict(id=i,status=status,attempts=attempts,http_status=code)\ncalls=[]\ndef sender(e,a):\n    calls.append(e["payload"]["value"]); return 200\nsecond=event();second["payload"]["value"]=9\neq(py("delivery_queue","deliver",[event(),second],sender),[row()]);eq(calls,[1])'}, {'name': 'timeout_exhaustion', 'code': 'def event(i="x"):\n    return {"id":i,"payload":{"value":1}}\ndef row(i="x", status="delivered", attempts=1, code=200):\n    return dict(id=i,status=status,attempts=attempts,http_status=code)\ndef sender(e,a):\n    raise TimeoutError("temporary")\neq(py("delivery_queue","deliver",[event()],sender,2),[row(status="exhausted",attempts=2,code=None)])'}, {'name': 'retry_server_limit', 'code': 'def event(i="x"):\n    return {"id":i,"payload":{"value":1}}\ndef row(i="x", status="delivered", attempts=1, code=200):\n    return dict(id=i,status=status,attempts=attempts,http_status=code)\neq(py("delivery_queue","deliver",[event()],lambda e,a:503,1),[row(status="exhausted",code=503)])'}, {'name': 'redirect_is_permanent', 'code': 'def event(i="x"):\n    return {"id":i,"payload":{"value":1}}\ndef row(i="x", status="delivered", attempts=1, code=200):\n    return dict(id=i,status=status,attempts=attempts,http_status=code)\neq(py("delivery_queue","deliver",[event()],lambda e,a:302),[row(status="failed",code=302)])'}, {'name': 'validate_before_sending', 'code': 'def event(i="x"):\n    return {"id":i,"payload":{"value":1}}\ndef row(i="x", status="delivered", attempts=1, code=200):\n    return dict(id=i,status=status,attempts=attempts,http_status=code)\ncalls=[]\ndef sender(e,a):\n    calls.append(1); return 200\nfor limit in [0,-1,True,1.2]:\n    raises(ValueError,lambda limit=limit:py("delivery_queue","deliver",[event()],sender,limit))\nraises(ValueError,lambda:py("delivery_queue","deliver",[event(),event("")],sender));eq(calls,[])'}, {'name': 'deep_copy_each_attempt', 'code': 'def event(i="x"):\n    return {"id":i,"payload":{"value":1}}\ndef row(i="x", status="delivered", attempts=1, code=200):\n    return dict(id=i,status=status,attempts=attempts,http_status=code)\nevents=[event()];old=copy.deepcopy(events); seen=[]\ndef sender(e,a):\n    seen.append(e["payload"]["value"]);e["payload"]["value"]=99\n    return 500 if a==1 else 200\npy("delivery_queue","deliver",events,sender);eq(events,old);eq(seen,[1,1])'}, {'name': 'empty_and_other_exception', 'code': 'def event(i="x"):\n    return {"id":i,"payload":{"value":1}}\ndef row(i="x", status="delivered", attempts=1, code=200):\n    return dict(id=i,status=status,attempts=attempts,http_status=code)\neq(py("delivery_queue","deliver",[],lambda e,a:200),[])\ndef sender(e,a):\n    raise RuntimeError("programmer error")\nraises(RuntimeError,lambda:py("delivery_queue","deliver",[event()],sender))'}]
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
