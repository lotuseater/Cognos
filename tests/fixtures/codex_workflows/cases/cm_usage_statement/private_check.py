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

CHECKS = [{'name': 'allowance_and_adjustment', 'code': 'def e(i="x",account="A",units=1,month="2026-04"):\n    return dict(id=i,account=account,units=units,month=month)\ndef row(account="A",units=1,free=0,price=100):\n    billable=max(0,units-free)\n    return dict(account=account,units=units,free_units=free,billable_units=billable,charge_cents=billable*price)\ndef result(rows,month="2026-04"):\n    return dict(month=month,accounts=rows,total_cents=sum(r["charge_cents"] for r in rows))\nevents=[e("a",units=10),e("b",units=-3)];plans={"A":{"free_units":2,"price_cents":7}}\neq(py("usage_statement","make_statement",events,"2026-04",plans),result([row(units=7,free=2,price=7)]))'}, {'name': 'case_sensitive_accounts', 'code': 'def e(i="x",account="A",units=1,month="2026-04"):\n    return dict(id=i,account=account,units=units,month=month)\ndef row(account="A",units=1,free=0,price=100):\n    billable=max(0,units-free)\n    return dict(account=account,units=units,free_units=free,billable_units=billable,charge_cents=billable*price)\ndef result(rows,month="2026-04"):\n    return dict(month=month,accounts=rows,total_cents=sum(r["charge_cents"] for r in rows))\neq(py("usage_statement","make_statement",[e("x","a"),e("x","A",2)],"2026-04",{}),result([row("A",2),row("a",1)]))'}, {'name': 'first_duplicate', 'code': 'def e(i="x",account="A",units=1,month="2026-04"):\n    return dict(id=i,account=account,units=units,month=month)\ndef row(account="A",units=1,free=0,price=100):\n    billable=max(0,units-free)\n    return dict(account=account,units=units,free_units=free,billable_units=billable,charge_cents=billable*price)\ndef result(rows,month="2026-04"):\n    return dict(month=month,accounts=rows,total_cents=sum(r["charge_cents"] for r in rows))\neq(py("usage_statement","make_statement",[e(units=2),e(units=99)],"2026-04",{}),result([row(units=2)]))'}, {'name': 'filter_before_dedupe', 'code': 'def e(i="x",account="A",units=1,month="2026-04"):\n    return dict(id=i,account=account,units=units,month=month)\ndef row(account="A",units=1,free=0,price=100):\n    billable=max(0,units-free)\n    return dict(account=account,units=units,free_units=free,billable_units=billable,charge_cents=billable*price)\ndef result(rows,month="2026-04"):\n    return dict(month=month,accounts=rows,total_cents=sum(r["charge_cents"] for r in rows))\neq(py("usage_statement","make_statement",[e(month="2026-03",units=99),e(units=2)],"2026-04",{}),result([row(units=2)]))'}, {'name': 'negative_zero_account_retained', 'code': 'def e(i="x",account="A",units=1,month="2026-04"):\n    return dict(id=i,account=account,units=units,month=month)\ndef row(account="A",units=1,free=0,price=100):\n    billable=max(0,units-free)\n    return dict(account=account,units=units,free_units=free,billable_units=billable,charge_cents=billable*price)\ndef result(rows,month="2026-04"):\n    return dict(month=month,accounts=rows,total_cents=sum(r["charge_cents"] for r in rows))\neq(py("usage_statement","make_statement",[e("x",units=-9),e("z","B",0)],"2026-04",{}),result([row(units=-9),row("B",0)]))'}, {'name': 'large_exact_cents', 'code': 'def e(i="x",account="A",units=1,month="2026-04"):\n    return dict(id=i,account=account,units=units,month=month)\ndef row(account="A",units=1,free=0,price=100):\n    billable=max(0,units-free)\n    return dict(account=account,units=units,free_units=free,billable_units=billable,charge_cents=billable*price)\ndef result(rows,month="2026-04"):\n    return dict(month=month,accounts=rows,total_cents=sum(r["charge_cents"] for r in rows))\nunits=10**18+3;plans={"A":{"free_units":1,"price_cents":99}}\neq(py("usage_statement","make_statement",[e(units=units)],"2026-04",plans),result([row(units=units,free=1,price=99)]))'}, {'name': 'partial_plan_defaults', 'code': 'def e(i="x",account="A",units=1,month="2026-04"):\n    return dict(id=i,account=account,units=units,month=month)\ndef row(account="A",units=1,free=0,price=100):\n    billable=max(0,units-free)\n    return dict(account=account,units=units,free_units=free,billable_units=billable,charge_cents=billable*price)\ndef result(rows,month="2026-04"):\n    return dict(month=month,accounts=rows,total_cents=sum(r["charge_cents"] for r in rows))\neq(py("usage_statement","make_statement",[e(units=3)],"2026-04",{"A":{"free_units":2}}),result([row(units=3,free=2)]))\neq(py("usage_statement","make_statement",[e(units=3)],"2026-04",{"A":{"price_cents":0}}),result([row(units=3,price=0)]))'}, {'name': 'invalid_month', 'code': 'def e(i="x",account="A",units=1,month="2026-04"):\n    return dict(id=i,account=account,units=units,month=month)\ndef row(account="A",units=1,free=0,price=100):\n    billable=max(0,units-free)\n    return dict(account=account,units=units,free_units=free,billable_units=billable,charge_cents=billable*price)\ndef result(rows,month="2026-04"):\n    return dict(month=month,accounts=rows,total_cents=sum(r["charge_cents"] for r in rows))\nfor month in ["2026-00","2026-13","2026-4","２０２６-04","2026-04\\n",None]:\n    raises(ValueError,lambda month=month:py("usage_statement","make_statement",[],month,{}))'}, {'name': 'empty_selected_month', 'code': 'def e(i="x",account="A",units=1,month="2026-04"):\n    return dict(id=i,account=account,units=units,month=month)\ndef row(account="A",units=1,free=0,price=100):\n    billable=max(0,units-free)\n    return dict(account=account,units=units,free_units=free,billable_units=billable,charge_cents=billable*price)\ndef result(rows,month="2026-04"):\n    return dict(month=month,accounts=rows,total_cents=sum(r["charge_cents"] for r in rows))\neq(py("usage_statement","make_statement",[e(month="2026-03")],"2026-04",{}),result([]))'}, {'name': 'immutable', 'code': 'def e(i="x",account="A",units=1,month="2026-04"):\n    return dict(id=i,account=account,units=units,month=month)\ndef row(account="A",units=1,free=0,price=100):\n    billable=max(0,units-free)\n    return dict(account=account,units=units,free_units=free,billable_units=billable,charge_cents=billable*price)\ndef result(rows,month="2026-04"):\n    return dict(month=month,accounts=rows,total_cents=sum(r["charge_cents"] for r in rows))\nevents=[e("a",units=3),e("b",units=-2)];plans={"A":{"free_units":1}};old=copy.deepcopy((events,plans))\npy("usage_statement","make_statement",events,"2026-04",plans);eq((events,plans),old)'}]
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
