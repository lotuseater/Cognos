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

CHECKS = [{'name': 'utc_offset', 'code': 'def e(i, service="api", stamp="2026-04-01T12:00:00Z", level="ERROR", message="failure"):\n    return dict(id=i, service=service, stamp=stamp, level=level, message=message)\neq(py("event_report","summarize",[e("x",stamp="2026-04-02T00:30:00+02:00")],"2026-04-01"), [{\'service\': \'api\', \'count\': 1, \'last_message\': \'failure\'}])'}, {'name': 'first_duplicate', 'code': 'def e(i, service="api", stamp="2026-04-01T12:00:00Z", level="ERROR", message="failure"):\n    return dict(id=i, service=service, stamp=stamp, level=level, message=message)\neq(py("event_report","summarize",[e("x",message="first"),e("x",message="later")],"2026-04-01"), [{\'service\': \'api\', \'count\': 1, \'last_message\': \'first\'}])'}, {'name': 'case_and_order', 'code': 'def e(i, service="api", stamp="2026-04-01T12:00:00Z", level="ERROR", message="failure"):\n    return dict(id=i, service=service, stamp=stamp, level=level, message=message)\neq(py("event_report","summarize",[e("b","z"),e("c","a"),e("d","other",level="error")],"2026-04-01"), [{\'service\': \'a\', \'count\': 1, \'last_message\': \'failure\'}, {\'service\': \'z\', \'count\': 1, \'last_message\': \'failure\'}])'}, {'name': 'negative_offset', 'code': 'def e(i, service="api", stamp="2026-04-01T12:00:00Z", level="ERROR", message="failure"):\n    return dict(id=i, service=service, stamp=stamp, level=level, message=message)\neq(py("event_report","summarize",[e("x",stamp="2026-03-31T23:30:00-02:00")],"2026-04-01"), [{\'service\': \'api\', \'count\': 1, \'last_message\': \'failure\'}])'}, {'name': 'dedupe_before_level', 'code': 'def e(i, service="api", stamp="2026-04-01T12:00:00Z", level="ERROR", message="failure"):\n    return dict(id=i, service=service, stamp=stamp, level=level, message=message)\neq(py("event_report","summarize",[e("x",level="INFO"),e("x")],"2026-04-01"),[])'}, {'name': 'dedupe_before_day', 'code': 'def e(i, service="api", stamp="2026-04-01T12:00:00Z", level="ERROR", message="failure"):\n    return dict(id=i, service=service, stamp=stamp, level=level, message=message)\neq(py("event_report","summarize",[e("x",stamp="2026-03-31T12:00:00Z"),e("x")],"2026-04-01"),[])'}, {'name': 'input_order_message', 'code': 'def e(i, service="api", stamp="2026-04-01T12:00:00Z", level="ERROR", message="failure"):\n    return dict(id=i, service=service, stamp=stamp, level=level, message=message)\neq(py("event_report","summarize",[e("a",stamp="2026-04-01T23:00:00Z",message="late-clock"),e("b",stamp="2026-04-01T01:00:00Z",message="last-input")],"2026-04-01"), [{\'service\': \'api\', \'count\': 2, \'last_message\': \'last-input\'}])'}, {'name': 'empty', 'code': 'def e(i, service="api", stamp="2026-04-01T12:00:00Z", level="ERROR", message="failure"):\n    return dict(id=i, service=service, stamp=stamp, level=level, message=message)\neq(py("event_report","summarize",[],"2026-04-01"),[])\neq(py("event_report","summarize",[e("x",level="WARN")],"2026-04-01"),[])'}, {'name': 'immutable', 'code': 'def e(i, service="api", stamp="2026-04-01T12:00:00Z", level="ERROR", message="failure"):\n    return dict(id=i, service=service, stamp=stamp, level=level, message=message)\nevents=[e("x"),e("x",message="ignored")]; old=copy.deepcopy(events)\npy("event_report","summarize",events,"2026-04-01"); eq(events,old)'}, {'name': 'reject_naive', 'code': 'def e(i, service="api", stamp="2026-04-01T12:00:00Z", level="ERROR", message="failure"):\n    return dict(id=i, service=service, stamp=stamp, level=level, message=message)\nraises(ValueError,lambda:py("event_report","summarize",[e("x",stamp="2026-04-01T12:00:00")],"2026-04-01"))'}]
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
