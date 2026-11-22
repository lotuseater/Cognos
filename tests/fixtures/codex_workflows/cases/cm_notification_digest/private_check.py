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

CHECKS = [{'name': 'priority_and_cap', 'code': 'def e(i="x",recipient="a",severity="info",**extra):\n    return dict(id=i,recipient=recipient,severity=severity,subject="subject:"+i,channel="email",unread=True,**extra)\ndef row(recipient, ids, omitted=0):\n    return dict(recipient=recipient,items=[dict(id=i,subject="subject:"+i) for i in ids],omitted=omitted)\neq(py("notification_digest","build_digest",[e("i"),e("c",severity="critical"),e("w",severity="warning")],{}),[row("a",["c","w"],1)])'}, {'name': 'recipient_preferences', 'code': 'def e(i="x",recipient="a",severity="info",**extra):\n    return dict(id=i,recipient=recipient,severity=severity,subject="subject:"+i,channel="email",unread=True,**extra)\ndef row(recipient, ids, omitted=0):\n    return dict(recipient=recipient,items=[dict(id=i,subject="subject:"+i) for i in ids],omitted=omitted)\nevents=[e("x","z"),e("y","b"),e("w","b",severity="warning")]\neq(py("notification_digest","build_digest",events,{"z":{"enabled":False},"b":{"min_severity":"warning"}}),[row("b",["w"])])'}, {'name': 'first_occurrence', 'code': 'def e(i="x",recipient="a",severity="info",**extra):\n    return dict(id=i,recipient=recipient,severity=severity,subject="subject:"+i,channel="email",unread=True,**extra)\ndef row(recipient, ids, omitted=0):\n    return dict(recipient=recipient,items=[dict(id=i,subject="subject:"+i) for i in ids],omitted=omitted)\nevents=[e("x"),e("x",severity="critical"),e("y",severity="warning")]\neq(py("notification_digest","build_digest",events,{}),[row("a",["y","x"])])'}, {'name': 'zero_limit', 'code': 'def e(i="x",recipient="a",severity="info",**extra):\n    return dict(id=i,recipient=recipient,severity=severity,subject="subject:"+i,channel="email",unread=True,**extra)\ndef row(recipient, ids, omitted=0):\n    return dict(recipient=recipient,items=[dict(id=i,subject="subject:"+i) for i in ids],omitted=omitted)\neq(py("notification_digest","build_digest",[e()],{"a":{"limit":0}}),[row("a",[],1)])'}, {'name': 'channel_unread_before_dedupe', 'code': 'def e(i="x",recipient="a",severity="info",**extra):\n    return dict(id=i,recipient=recipient,severity=severity,subject="subject:"+i,channel="email",unread=True,**extra)\ndef row(recipient, ids, omitted=0):\n    return dict(recipient=recipient,items=[dict(id=i,subject="subject:"+i) for i in ids],omitted=omitted)\nevents=[e("x"),e("x"),e("y"),e("z")];events[0]["channel"]="sms";events[2]["unread"]=False;events[3]["channel"]="EMAIL"\neq(py("notification_digest","build_digest",events,{}),[])'}, {'name': 'id_scope_per_recipient', 'code': 'def e(i="x",recipient="a",severity="info",**extra):\n    return dict(id=i,recipient=recipient,severity=severity,subject="subject:"+i,channel="email",unread=True,**extra)\ndef row(recipient, ids, omitted=0):\n    return dict(recipient=recipient,items=[dict(id=i,subject="subject:"+i) for i in ids],omitted=omitted)\neq(py("notification_digest","build_digest",[e("x","z"),e("x","a")],{}),[row("a",["x"]),row("z",["x"])])'}, {'name': 'privacy_projection', 'code': 'def e(i="x",recipient="a",severity="info",**extra):\n    return dict(id=i,recipient=recipient,severity=severity,subject="subject:"+i,channel="email",unread=True,**extra)\ndef row(recipient, ids, omitted=0):\n    return dict(recipient=recipient,items=[dict(id=i,subject="subject:"+i) for i in ids],omitted=omitted)\neq(py("notification_digest","build_digest",[e("秘密",token="secret",internal={"tenant":4})],{}),[row("a",["秘密"])])'}, {'name': 'stable_severity_ties', 'code': 'def e(i="x",recipient="a",severity="info",**extra):\n    return dict(id=i,recipient=recipient,severity=severity,subject="subject:"+i,channel="email",unread=True,**extra)\ndef row(recipient, ids, omitted=0):\n    return dict(recipient=recipient,items=[dict(id=i,subject="subject:"+i) for i in ids],omitted=omitted)\neq(py("notification_digest","build_digest",[e("z",severity="warning"),e("a",severity="warning"),e("b",severity="warning")],{"a":{"limit":3}}),[row("a",["z","a","b"])])'}, {'name': 'empty_and_defaults', 'code': 'def e(i="x",recipient="a",severity="info",**extra):\n    return dict(id=i,recipient=recipient,severity=severity,subject="subject:"+i,channel="email",unread=True,**extra)\ndef row(recipient, ids, omitted=0):\n    return dict(recipient=recipient,items=[dict(id=i,subject="subject:"+i) for i in ids],omitted=omitted)\neq(py("notification_digest","build_digest",[],{}),[])\neq(py("notification_digest","build_digest",[e()],{"other":{"enabled":False}}),[row("a",["x"])])'}, {'name': 'immutable', 'code': 'def e(i="x",recipient="a",severity="info",**extra):\n    return dict(id=i,recipient=recipient,severity=severity,subject="subject:"+i,channel="email",unread=True,**extra)\ndef row(recipient, ids, omitted=0):\n    return dict(recipient=recipient,items=[dict(id=i,subject="subject:"+i) for i in ids],omitted=omitted)\nevents=[e("a"),e("b",severity="critical")];preferences={"a":{"limit":1}};old=copy.deepcopy((events,preferences))\npy("notification_digest","build_digest",events,preferences);eq((events,preferences),old)'}]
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
