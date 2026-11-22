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

CHECKS = [{'name': 'dependency_closure', 'code': 'def p(version="1",dependencies=()):\n    return dict(version=version,dependencies=list(dependencies))\ndef rows(*names):\n    return [dict(name=name,version="1") for name in names]\neq(py("release_api","build_release",{"app":p(dependencies=["lib"]),"lib":p()},["app"]),rows("lib","app"))'}, {'name': 'global_ready_order', 'code': 'def p(version="1",dependencies=()):\n    return dict(version=version,dependencies=list(dependencies))\ndef rows(*names):\n    return [dict(name=name,version="1") for name in names]\neq(py("release_api","build_release",{"a":p(dependencies=["z"]),"z":p(),"b":p()},["a","b"]),rows("b","z","a"))'}, {'name': 'cycle_is_error', 'code': 'def p(version="1",dependencies=()):\n    return dict(version=version,dependencies=list(dependencies))\ndef rows(*names):\n    return [dict(name=name,version="1") for name in names]\nraises(ValueError,lambda:py("release_api","build_release",{"a":p(dependencies=["b"]),"b":p(dependencies=["a"])},["a"]))'}, {'name': 'unknown_dependency', 'code': 'def p(version="1",dependencies=()):\n    return dict(version=version,dependencies=list(dependencies))\ndef rows(*names):\n    return [dict(name=name,version="1") for name in names]\nraises(ValueError,lambda:py("release_api","build_release",{"a":p(dependencies=["missing"])},["a"]))\nraises(ValueError,lambda:py("release_api","build_release",{},["missing"]))'}, {'name': 'duplicate_edges_roots', 'code': 'def p(version="1",dependencies=()):\n    return dict(version=version,dependencies=list(dependencies))\ndef rows(*names):\n    return [dict(name=name,version="1") for name in names]\neq(py("release_api","build_release",{"a":p(dependencies=["x","x"]),"x":p()},["a","a"]),rows("x","a"))'}, {'name': 'unreachable_invalid', 'code': 'def p(version="1",dependencies=()):\n    return dict(version=version,dependencies=list(dependencies))\ndef rows(*names):\n    return [dict(name=name,version="1") for name in names]\npackages={"ok":p(),"bad":{},"cycle":p(dependencies=["cycle"])}\neq(py("release_api","build_release",packages,["ok"]),rows("ok"));eq(py("release_api","build_release",packages,[]),[])'}, {'name': 'validate_version', 'code': 'def p(version="1",dependencies=()):\n    return dict(version=version,dependencies=list(dependencies))\ndef rows(*names):\n    return [dict(name=name,version="1") for name in names]\nfor package in [p(version=""),p(version=3),dict(version="1",dependencies="x")]:\n    raises(ValueError,lambda package=package:py("release_api","build_release",{"a":package},["a"]))'}, {'name': 'self_cycle', 'code': 'def p(version="1",dependencies=()):\n    return dict(version=version,dependencies=list(dependencies))\ndef rows(*names):\n    return [dict(name=name,version="1") for name in names]\nraises(ValueError,lambda:py("release_api","build_release",{"a":p(dependencies=["a"])},["a"]))'}, {'name': 'ordering_invariance', 'code': 'def p(version="1",dependencies=()):\n    return dict(version=version,dependencies=list(dependencies))\ndef rows(*names):\n    return [dict(name=name,version="1") for name in names]\npackages={"c":p(dependencies=["b","a"]),"b":p(),"a":p()}\nfirst=py("release_api","build_release",packages,["c","a"]);eq(first,rows("a","b","c"))\neq(py("release_api","build_release",dict(reversed(list(packages.items()))),["a","c"]),first)'}, {'name': 'immutable_and_versions', 'code': 'def p(version="1",dependencies=()):\n    return dict(version=version,dependencies=list(dependencies))\ndef rows(*names):\n    return [dict(name=name,version="1") for name in names]\npackages={"a":p(version="v2-beta")};roots=["a"];old=copy.deepcopy((packages,roots))\nresult=py("release_api","build_release",packages,roots);eq(result,[dict(name="a",version="v2-beta")]);result[0]["version"]="other";eq((packages,roots),old)'}]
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
