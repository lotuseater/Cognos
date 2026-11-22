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

CHECKS = [{'name': 'page_does_not_change_totals', 'code': 'def data(pairs, **request):\n    return dict(rows=[dict(team=team,value=value) for team,value in pairs],request=request)\ndef group(team, count, total):\n    return dict(team=team,count=count,sum=total,average=total/count if count else None)\ndef out(rows,total_groups,count,total):\n    return dict(groups=rows,total_groups=total_groups,totals=dict(count=count,sum=total,average=total/count if count else None))\nparity(data([("a",10),("b",20)],limit=1),out([group("a",1,10)],2,2,30))'}, {'name': 'weighted_fact_average', 'code': 'def data(pairs, **request):\n    return dict(rows=[dict(team=team,value=value) for team,value in pairs],request=request)\ndef group(team, count, total):\n    return dict(team=team,count=count,sum=total,average=total/count if count else None)\ndef out(rows,total_groups,count,total):\n    return dict(groups=rows,total_groups=total_groups,totals=dict(count=count,sum=total,average=total/count if count else None))\nparity(data([("a",10),("a",20),("b",90)]),out([group("a",2,30),group("b",1,90)],2,3,120))'}, {'name': 'filter_then_group', 'code': 'def data(pairs, **request):\n    return dict(rows=[dict(team=team,value=value) for team,value in pairs],request=request)\ndef group(team, count, total):\n    return dict(team=team,count=count,sum=total,average=total/count if count else None)\ndef out(rows,total_groups,count,total):\n    return dict(groups=rows,total_groups=total_groups,totals=dict(count=count,sum=total,average=total/count if count else None))\nparity(data([("a",1),("a",5),("b",9)],minimum=5),out([group("a",1,5),group("b",1,9)],2,2,14))'}, {'name': 'empty_totals', 'code': 'def data(pairs, **request):\n    return dict(rows=[dict(team=team,value=value) for team,value in pairs],request=request)\ndef group(team, count, total):\n    return dict(team=team,count=count,sum=total,average=total/count if count else None)\ndef out(rows,total_groups,count,total):\n    return dict(groups=rows,total_groups=total_groups,totals=dict(count=count,sum=total,average=total/count if count else None))\nparity(data([]),out([],0,0,0));parity(data([("x",-1)],minimum=0),out([],0,0,0))'}, {'name': 'zero_limit_preserves_totals', 'code': 'def data(pairs, **request):\n    return dict(rows=[dict(team=team,value=value) for team,value in pairs],request=request)\ndef group(team, count, total):\n    return dict(team=team,count=count,sum=total,average=total/count if count else None)\ndef out(rows,total_groups,count,total):\n    return dict(groups=rows,total_groups=total_groups,totals=dict(count=count,sum=total,average=total/count if count else None))\nparity(data([("a",1),("b",3)],limit=0),out([],2,2,4))'}, {'name': 'offset_past_and_sorted', 'code': 'def data(pairs, **request):\n    return dict(rows=[dict(team=team,value=value) for team,value in pairs],request=request)\ndef group(team, count, total):\n    return dict(team=team,count=count,sum=total,average=total/count if count else None)\ndef out(rows,total_groups,count,total):\n    return dict(groups=rows,total_groups=total_groups,totals=dict(count=count,sum=total,average=total/count if count else None))\nparity(data([("z",9),("a",1),("m",4)],offset=1,limit=1),out([group("m",1,4)],3,3,14));parity(data([("a",1)],offset=7),out([],1,1,1))'}, {'name': 'invalid_requests', 'code': 'def data(pairs, **request):\n    return dict(rows=[dict(team=team,value=value) for team,value in pairs],request=request)\ndef group(team, count, total):\n    return dict(team=team,count=count,sum=total,average=total/count if count else None)\ndef out(rows,total_groups,count,total):\n    return dict(groups=rows,total_groups=total_groups,totals=dict(count=count,sum=total,average=total/count if count else None))\nfor request in [dict(offset=-1),dict(limit=True),dict(limit=None),dict(offset=None),dict(limit=1.5),dict(minimum=False)]:\n    parity(data([],**request),{"error":"invalid_request"})\nparity(data([("a",2)],offset=0.0,limit=1.0,minimum=0.0),out([group("a",1,2)],1,1,2))'}, {'name': 'negative_zero_duplicate_facts', 'code': 'def data(pairs, **request):\n    return dict(rows=[dict(team=team,value=value) for team,value in pairs],request=request)\ndef group(team, count, total):\n    return dict(team=team,count=count,sum=total,average=total/count if count else None)\ndef out(rows,total_groups,count,total):\n    return dict(groups=rows,total_groups=total_groups,totals=dict(count=count,sum=total,average=total/count if count else None))\nparity(data([("a",-4),("a",0),("a",-4),("b",8)]),out([group("a",3,-8),group("b",1,8)],2,4,0))'}, {'name': 'permutation_invariance', 'code': 'def data(pairs, **request):\n    return dict(rows=[dict(team=team,value=value) for team,value in pairs],request=request)\ndef group(team, count, total):\n    return dict(team=team,count=count,sum=total,average=total/count if count else None)\ndef out(rows,total_groups,count,total):\n    return dict(groups=rows,total_groups=total_groups,totals=dict(count=count,sum=total,average=total/count if count else None))\npairs=[("z",9),("a",1),("a",3)];expected=out([group("a",2,4),group("z",1,9)],2,3,13)\nparity(data(pairs),expected);parity(data(list(reversed(pairs))),expected)'}, {'name': 'python_payload_immutable', 'code': 'def data(pairs, **request):\n    return dict(rows=[dict(team=team,value=value) for team,value in pairs],request=request)\ndef group(team, count, total):\n    return dict(team=team,count=count,sum=total,average=total/count if count else None)\ndef out(rows,total_groups,count,total):\n    return dict(groups=rows,total_groups=total_groups,totals=dict(count=count,sum=total,average=total/count if count else None))\npayload=data([("z",2),("a",1)],offset=1);old=copy.deepcopy(payload);py("engine","run_query",payload);eq(payload,old)'}]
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
