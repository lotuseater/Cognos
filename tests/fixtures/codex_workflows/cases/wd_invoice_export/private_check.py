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

CHECKS = [{'name': 'half_cent', 'code': 'def o(i="a", name="Ada", cents=100, quantity=1, cancelled=False):\n    return dict(id=i,customer=name,items=[dict(price_cents=cents,quantity=quantity)],cancelled=cancelled)\nheader="order_id,customer,subtotal_cents,tax_cents,total_cents\\n"\neq(py("invoice_export","export_csv",[o(cents=1)],5000),header+"a,Ada,1,1,2\\n")'}, {'name': 'quoted_customer', 'code': 'def o(i="a", name="Ada", cents=100, quantity=1, cancelled=False):\n    return dict(id=i,customer=name,items=[dict(price_cents=cents,quantity=quantity)],cancelled=cancelled)\nheader="order_id,customer,subtotal_cents,tax_cents,total_cents\\n"\neq(py("invoice_export","export_csv",[o(name=\'A, "B"\')],0),header+\'a,"A, ""B""",100,0,100\\n\')'}, {'name': 'cancelled_and_order', 'code': 'def o(i="a", name="Ada", cents=100, quantity=1, cancelled=False):\n    return dict(id=i,customer=name,items=[dict(price_cents=cents,quantity=quantity)],cancelled=cancelled)\nheader="order_id,customer,subtotal_cents,tax_cents,total_cents\\n"\neq(py("invoice_export","export_csv",[o("z"),o("x",cancelled=True),o("a",cents=0)],0),header+"z,Ada,100,0,100\\na,Ada,0,0,0\\n")'}, {'name': 'negative_half', 'code': 'def o(i="a", name="Ada", cents=100, quantity=1, cancelled=False):\n    return dict(id=i,customer=name,items=[dict(price_cents=cents,quantity=quantity)],cancelled=cancelled)\nheader="order_id,customer,subtotal_cents,tax_cents,total_cents\\n"\neq(py("invoice_export","export_csv",[o(cents=-1)],5000),header+"a,Ada,-1,-1,-2\\n")'}, {'name': 'whole_order_rounding', 'code': 'def o(i="a", name="Ada", cents=100, quantity=1, cancelled=False):\n    return dict(id=i,customer=name,items=[dict(price_cents=cents,quantity=quantity)],cancelled=cancelled)\nheader="order_id,customer,subtotal_cents,tax_cents,total_cents\\n"\nitem=o(); item["items"]=[dict(price_cents=1,quantity=1),dict(price_cents=1,quantity=1)]\neq(py("invoice_export","export_csv",[item],2500),header+"a,Ada,2,1,3\\n")'}, {'name': 'large_integer_money', 'code': 'def o(i="a", name="Ada", cents=100, quantity=1, cancelled=False):\n    return dict(id=i,customer=name,items=[dict(price_cents=cents,quantity=quantity)],cancelled=cancelled)\nheader="order_id,customer,subtotal_cents,tax_cents,total_cents\\n"\namount=10**18+1\ntax=(amount*1750+5000)//10000\neq(py("invoice_export","export_csv",[o(cents=amount)],1750),header+f"a,Ada,{amount},{tax},{amount+tax}\\n")'}, {'name': 'unicode_newline', 'code': 'def o(i="a", name="Ada", cents=100, quantity=1, cancelled=False):\n    return dict(id=i,customer=name,items=[dict(price_cents=cents,quantity=quantity)],cancelled=cancelled)\nheader="order_id,customer,subtotal_cents,tax_cents,total_cents\\n"\neq(py("invoice_export","export_csv",[o(name="Zoë\\n東京")],0),header+\'a,"Zoë\\n東京",100,0,100\\n\')'}, {'name': 'empty', 'code': 'def o(i="a", name="Ada", cents=100, quantity=1, cancelled=False):\n    return dict(id=i,customer=name,items=[dict(price_cents=cents,quantity=quantity)],cancelled=cancelled)\nheader="order_id,customer,subtotal_cents,tax_cents,total_cents\\n"\neq(py("invoice_export","export_csv",[],0),header)'}, {'name': 'invalid_tax', 'code': 'def o(i="a", name="Ada", cents=100, quantity=1, cancelled=False):\n    return dict(id=i,customer=name,items=[dict(price_cents=cents,quantity=quantity)],cancelled=cancelled)\nheader="order_id,customer,subtotal_cents,tax_cents,total_cents\\n"\nfor rate in [True,-1,10001,0.5,"5"]:\n    raises(ValueError,lambda rate=rate:py("invoice_export","export_csv",[],rate))'}, {'name': 'immutable', 'code': 'def o(i="a", name="Ada", cents=100, quantity=1, cancelled=False):\n    return dict(id=i,customer=name,items=[dict(price_cents=cents,quantity=quantity)],cancelled=cancelled)\nheader="order_id,customer,subtotal_cents,tax_cents,total_cents\\n"\nitems=[o("z"),o("a")]; old=copy.deepcopy(items)\npy("invoice_export","export_csv",items,2500); eq(items,old)'}]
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
