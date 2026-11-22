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

CHECKS = [{'name': 'numeric_latest', 'code': 'def publish(version="1.0.0",body=None,name="schema"):\n    return dict(op="publish",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef get(version=None,name="schema"):\n    return dict(op="get",id=name,version=version)\ndef status(value):\n    return dict(status=value)\ndef found(version="1.0.0",body=None,name="schema"):\n    return dict(status="ok",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef run(operations,results):\n    parity(dict(operations=operations),dict(results=results))\nrun([publish("1.9.0"),publish("1.10.0"),get()],[status("created"),status("created"),found("1.10.0")])'}, {'name': 'immutable_conflict', 'code': 'def publish(version="1.0.0",body=None,name="schema"):\n    return dict(op="publish",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef get(version=None,name="schema"):\n    return dict(op="get",id=name,version=version)\ndef status(value):\n    return dict(status=value)\ndef found(version="1.0.0",body=None,name="schema"):\n    return dict(status="ok",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef run(operations,results):\n    parity(dict(operations=operations),dict(results=results))\nrun([publish(),publish(body={"fields":["y"]}),get()],[status("created"),status("conflict"),found()])'}, {'name': 'independent_ids', 'code': 'def publish(version="1.0.0",body=None,name="schema"):\n    return dict(op="publish",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef get(version=None,name="schema"):\n    return dict(op="get",id=name,version=version)\ndef status(value):\n    return dict(status=value)\ndef found(version="1.0.0",body=None,name="schema"):\n    return dict(status="ok",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef run(operations,results):\n    parity(dict(operations=operations),dict(results=results))\nrun([publish(name="A"),publish("2.0.0",name="a"),get(name="A"),get(name="a")],[status("created"),status("created"),found(name="A"),found("2.0.0",name="a")])'}, {'name': 'equal_body_key_order', 'code': 'def publish(version="1.0.0",body=None,name="schema"):\n    return dict(op="publish",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef get(version=None,name="schema"):\n    return dict(op="get",id=name,version=version)\ndef status(value):\n    return dict(status=value)\ndef found(version="1.0.0",body=None,name="schema"):\n    return dict(status="ok",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef run(operations,results):\n    parity(dict(operations=operations),dict(results=results))\nbody={"a":{"x":1,"y":2},"b":[1,2]};other={"b":[1,2],"a":{"y":2,"x":1}}\nrun([publish(body=body),publish(body=other),publish(body={"a":{"x":1,"y":2},"b":[2,1]})],[status("created"),status("unchanged"),status("conflict")])\nrun([publish(body={"x":True}),publish(body={"x":1})],[status("created"),status("conflict")])\nrun([publish(body={"x":1}),publish(body={"x":1.0})],[status("created"),status("unchanged")])'}, {'name': 'invalid_versions_atomic', 'code': 'def publish(version="1.0.0",body=None,name="schema"):\n    return dict(op="publish",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef get(version=None,name="schema"):\n    return dict(op="get",id=name,version=version)\ndef status(value):\n    return dict(status=value)\ndef found(version="1.0.0",body=None,name="schema"):\n    return dict(status="ok",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef run(operations,results):\n    parity(dict(operations=operations),dict(results=results))\nbad=["01.0.0","1.0","1.-1.0","1.0.0\\n","1000000.0.0",True]\nops=[publish()]+[publish(v) for v in bad]+[get()]\nrun(ops,[status("created")]+[status("invalid") for v in bad]+[found()])'}, {'name': 'missing_and_invalid_get', 'code': 'def publish(version="1.0.0",body=None,name="schema"):\n    return dict(op="publish",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef get(version=None,name="schema"):\n    return dict(op="get",id=name,version=version)\ndef status(value):\n    return dict(status=value)\ndef found(version="1.0.0",body=None,name="schema"):\n    return dict(status="ok",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef run(operations,results):\n    parity(dict(operations=operations),dict(results=results))\nrun([get(),publish(),get("2.0.0"),get("v1")],[status("not_found"),status("created"),status("not_found"),status("invalid")])'}, {'name': 'out_of_order_publish', 'code': 'def publish(version="1.0.0",body=None,name="schema"):\n    return dict(op="publish",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef get(version=None,name="schema"):\n    return dict(op="get",id=name,version=version)\ndef status(value):\n    return dict(status=value)\ndef found(version="1.0.0",body=None,name="schema"):\n    return dict(status="ok",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef run(operations,results):\n    parity(dict(operations=operations),dict(results=results))\nrun([publish("2.0.0"),publish("1.99.99"),publish("2.0.1"),get(),get("1.99.99")],[status("created")]*3+[found("2.0.1"),found("1.99.99")])'}, {'name': 'zero_and_special_ids', 'code': 'def publish(version="1.0.0",body=None,name="schema"):\n    return dict(op="publish",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef get(version=None,name="schema"):\n    return dict(op="get",id=name,version=version)\ndef status(value):\n    return dict(status=value)\ndef found(version="1.0.0",body=None,name="schema"):\n    return dict(status="ok",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef run(operations,results):\n    parity(dict(operations=operations),dict(results=results))\nrun([publish("0.0.0",name="__proto__"),publish("1.0.0",name="東京"),get(name="__proto__"),get(name="東京")],[status("created"),status("created"),found("0.0.0",name="__proto__"),found(name="東京")])'}, {'name': 'invalid_operation_body', 'code': 'def publish(version="1.0.0",body=None,name="schema"):\n    return dict(op="publish",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef get(version=None,name="schema"):\n    return dict(op="get",id=name,version=version)\ndef status(value):\n    return dict(status=value)\ndef found(version="1.0.0",body=None,name="schema"):\n    return dict(status="ok",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef run(operations,results):\n    parity(dict(operations=operations),dict(results=results))\nrun([dict(op="delete",id="schema"),publish(name=""),dict(op="publish",id="schema",version="1.0.0",body=[]),get()],[status("invalid")]*3+[status("not_found")])'}, {'name': 'snapshots_and_input_immutable', 'code': 'def publish(version="1.0.0",body=None,name="schema"):\n    return dict(op="publish",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef get(version=None,name="schema"):\n    return dict(op="get",id=name,version=version)\ndef status(value):\n    return dict(status=value)\ndef found(version="1.0.0",body=None,name="schema"):\n    return dict(status="ok",id=name,version=version,body={"fields":["x"]} if body is None else body)\ndef run(operations,results):\n    parity(dict(operations=operations),dict(results=results))\nops=[publish(body={"nested":{"v":1}}),get(),publish("1.1.0",body={"nested":{"v":2}}),get()]\nexpected=[status("created"),found(body={"nested":{"v":1}}),status("created"),found("1.1.0",body={"nested":{"v":2}})]\nrun(ops,expected);payload=dict(operations=ops);old=copy.deepcopy(payload);result=py("engine","run_query",payload);eq(result,dict(results=expected));eq(payload,old);result["results"][1]["body"]["nested"]["v"]=8;eq(py("engine","run_query",payload),dict(results=expected))\nsame=[publish(body={"nested":{"v":1}}),get(),get()]\nsnapshots=py("engine","run_query",dict(operations=same))\nsnapshots["results"][1]["body"]["nested"]["v"]=99\neq(snapshots["results"][2]["body"]["nested"]["v"],1)\nimport subprocess\njs="import {runQuery} from \'./engine.mjs\';const ops=[{op:\'publish\',id:\'schema\',version:\'1.0.0\',body:{nested:{v:1}}},{op:\'get\',id:\'schema\'},{op:\'get\',id:\'schema\'}];const r=runQuery({operations:ops});r.results[1].body.nested.v=99;if(r.results[2].body.nested.v!==1)throw new Error(\'get snapshots alias each other\');"\nnode=subprocess.run(["node","--input-type=module","-e",js],cwd=project,text=True,capture_output=True,timeout=5)\nif node.returncode:raise AssertionError(node.stderr[-1200:])'}]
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
