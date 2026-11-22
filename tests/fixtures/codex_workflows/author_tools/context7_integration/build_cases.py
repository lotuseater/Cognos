#!/usr/bin/env python3
"""Controller-only fixture authoring. Never include this directory in solver copies."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "cases"

def src(s):
    return textwrap.dedent(s).lstrip("\n")

CHECKER = r'''#!/usr/bin/env python3
"""Standalone requirement-group checker; no third-party packages required."""
import argparse
import copy
import importlib
import json
from pathlib import Path
import subprocess
import sys
import traceback

CHECKS = __CHECKS__
ALLOW_EQUIVALENT_JSON_NUMBERS = __ALLOW_JSON_NUMBERS__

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
'''

PROVENANCE = {
    "wizard_diagnostics": ["https://github.com/lotuseater/WizardErasmus/blob/4f2b4faeaa085115d14df3af8c99ef6cd44ad957/src/mcp/error_triage_hook.py", "https://github.com/lotuseater/WizardErasmus/blob/4f2b4faeaa085115d14df3af8c99ef6cd44ad957/src/mcp/syntax_check_hook.py"],
    "wizard_recovery": ["https://github.com/lotuseater/WizardErasmus/blob/4f2b4faeaa085115d14df3af8c99ef6cd44ad957/src/team_app/team_workflow_controller_internal.h", "https://github.com/lotuseater/WizardErasmus/blob/4f2b4faeaa085115d14df3af8c99ef6cd44ad957/src/team_app/team_workflow_phases.cpp"],
    "codex_task_memory": ["https://github.com/lotuseater/codex/blob/f000afaffe781ef39e596e85786a94c966d9d964/codex-rs/task-memory/src/lib.rs", "https://github.com/lotuseater/codex/blob/f000afaffe781ef39e596e85786a94c966d9d964/codex-rs/core/src/task_memory.rs"],
    "slava_contracts": ["https://github.com/lotuseater/SlavaTask/blob/4d08754c4295a9cd40791103f5f96e2cd2f49b72/docs/07-api-contract.md", "https://github.com/lotuseater/SlavaTask/blob/4d08754c4295a9cd40791103f5f96e2cd2f49b72/server/php/src/Kernel/QueryPlanner.php", "https://github.com/lotuseater/SlavaTask/blob/4d08754c4295a9cd40791103f5f96e2cd2f49b72/server/php/src/Storage/EavStore.php"],
}

ALL = []
def case(case_id, mechanism, title, contract, start, reference, checks, mutant,
         *, history=None, partial=None, recovery_kind=None):
    assert len(checks) == 10 and all(c[0] == ("public" if i < 3 else "hidden") for i,c in enumerate(checks))
    assert set(start) == set(reference)
    ALL.append(dict(id=case_id, mechanism=mechanism, title=title, contract=contract,
                    start=start, reference=reference, checks=checks, mutant=mutant,
                    history=history, partial=partial, recovery_kind=recovery_kind))

def check(tier, name, requirements, code):
    return (tier, name, requirements, src(code))

def register_diagnostics():
    ref = {
      "event_dates.py": src('''
        from datetime import datetime, timezone
        def utc_day(stamp):
            parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("timestamp requires an offset")
            return parsed.astimezone(timezone.utc).date().isoformat()
      '''),
      "event_grouping.py": src('''
        def first_events(events):
            seen = set()
            for event in events:
                if event["id"] not in seen:
                    seen.add(event["id"])
                    yield event
        def aggregate(events):
            groups = {}
            for event in events:
                key = event["service"]
                row = groups.setdefault(key, {"service": key, "count": 0, "last_message": ""})
                row["count"] += 1
                row["last_message"] = event["message"]
            return [groups[key] for key in sorted(groups)]
      '''),
      "event_report.py": src('''
        from event_dates import utc_day
        from event_grouping import first_events, aggregate
        def summarize(events, day):
            eligible = (e for e in first_events(events)
                        if e["level"] == "ERROR" and utc_day(e["stamp"]) == day)
            return aggregate(eligible)
      '''),
    }
    start = dict(ref)
    start["event_dates.py"] = 'def utc_day(stamp):\n    return stamp[:10]\n'
    start["event_grouping.py"] = src('''
        def first_events(events):
            return {event["id"]: event for event in events}.values()
        def aggregate(events):
            groups = {}
            for event in events:
                key = event["service"]
                row = groups.setdefault(key, {"service": key, "count": 0, "last_message": ""})
                row["count"] += 1
                row["last_message"] = event["message"]
            return list(groups.values())
    ''')
    start["event_report.py"] = ref["event_report.py"].replace('e["level"] == "ERROR"', 'e["level"].upper() == "ERROR"')
    event = 'def e(i, service="api", stamp="2026-04-01T12:00:00Z", level="ERROR", message="failure"):\n    return dict(id=i, service=service, stamp=stamp, level=level, message=message)\n'
    row = lambda n=1,m="failure",s="api": {"service":s,"count":n,"last_message":m}
    c = lambda tier,name,reqs,body: check(tier,name,reqs,event+body)
    case("wd_event_digest", "wizard_diagnostics", "Repair the UTC error digest", [
      "R1: event_report.summarize(events, day) returns rows with service, count and last_message for exact uppercase ERROR events on the requested UTC calendar day. All timestamps are ISO-8601 with Z or an explicit offset; a naive timestamp examined for an ERROR event raises ValueError.",
      "R2: Deduplicate by id across the complete input batch before filtering. The first occurrence wins, including when it is an INFO event or is outside the requested day.",
      "R3: Group by the exact service string, sort output by Python string order, count eligible events, and take last_message from the last eligible event in input order (not timestamp order).",
      "R4: Empty input or no eligible events produces []; inputs and nested event objects must remain unchanged.",
    ],start,ref,[
      c("public","utc_offset",["R1"],f'eq(py("event_report","summarize",[e("x",stamp="2026-04-02T00:30:00+02:00")],"2026-04-01"), {[row()]!r})'),
      c("public","first_duplicate",["R2","R3"],f'eq(py("event_report","summarize",[e("x",message="first"),e("x",message="later")],"2026-04-01"), {[row(m="first")]!r})'),
      c("public","case_and_order",["R1","R3"],f'eq(py("event_report","summarize",[e("b","z"),e("c","a"),e("d","other",level="error")],"2026-04-01"), {[row(s="a"),row(s="z")]!r})'),
      c("hidden","negative_offset",["R1"],f'eq(py("event_report","summarize",[e("x",stamp="2026-03-31T23:30:00-02:00")],"2026-04-01"), {[row()]!r})'),
      c("hidden","dedupe_before_level",["R2"],'eq(py("event_report","summarize",[e("x",level="INFO"),e("x")],"2026-04-01"),[])'),
      c("hidden","dedupe_before_day",["R2"],'eq(py("event_report","summarize",[e("x",stamp="2026-03-31T12:00:00Z"),e("x")],"2026-04-01"),[])'),
      c("hidden","input_order_message",["R3"],f'eq(py("event_report","summarize",[e("a",stamp="2026-04-01T23:00:00Z",message="late-clock"),e("b",stamp="2026-04-01T01:00:00Z",message="last-input")],"2026-04-01"), {[row(2,"last-input")]!r})'),
      c("hidden","empty",["R4"],'eq(py("event_report","summarize",[],"2026-04-01"),[])\neq(py("event_report","summarize",[e("x",level="WARN")],"2026-04-01"),[])'),
      c("hidden","immutable",["R4"],'events=[e("x"),e("x",message="ignored")]; old=copy.deepcopy(events)\npy("event_report","summarize",events,"2026-04-01"); eq(events,old)'),
      c("hidden","reject_naive",["R1"],'raises(ValueError,lambda:py("event_report","summarize",[e("x",stamp="2026-04-01T12:00:00")],"2026-04-01"))'),
    ],("event_report.py",'e["level"] == "ERROR"','e["level"].upper() == "ERROR"'))

    ref = {
      "invoice_math.py": src('''
        def total_order(order, tax_bps):
            subtotal = sum(item["price_cents"] * item["quantity"] for item in order["items"])
            magnitude = (abs(subtotal) * tax_bps + 5000) // 10000
            tax = -magnitude if subtotal < 0 else magnitude
            return subtotal, tax, subtotal + tax
      '''),
      "invoice_format.py": src('''
        import csv
        import io
        def encode(rows):
            stream = io.StringIO(newline="")
            writer = csv.writer(stream, lineterminator="\\n")
            writer.writerow(["order_id", "customer", "subtotal_cents", "tax_cents", "total_cents"])
            writer.writerows(rows)
            return stream.getvalue()
      '''),
      "invoice_export.py": src('''
        from invoice_math import total_order
        from invoice_format import encode
        def export_csv(orders, tax_bps):
            if type(tax_bps) is not int or not 0 <= tax_bps <= 10000:
                raise ValueError("tax_bps must be an integer from 0 through 10000")
            return encode([[o["id"], o["customer"], *total_order(o, tax_bps)]
                           for o in orders if not o.get("cancelled", False)])
      '''),
    }
    start = dict(ref)
    start["invoice_math.py"] = src('''
        def total_order(order, tax_bps):
            subtotal = sum(item["price_cents"] * item["quantity"] for item in order["items"])
            tax = round(subtotal * tax_bps / 10000)
            return subtotal, tax, subtotal + tax
    ''')
    start["invoice_format.py"] = 'def encode(rows):\n    header = "order_id,customer,subtotal_cents,tax_cents,total_cents\\n"\n    return header + "".join(",".join(map(str,row)) + "\\n" for row in rows)\n'
    start["invoice_export.py"] = ref["invoice_export.py"].replace('for o in orders if not o.get("cancelled", False)', 'for o in sorted(orders,key=lambda item:item["id"])')
    pre = 'def o(i="a", name="Ada", cents=100, quantity=1, cancelled=False):\n    return dict(id=i,customer=name,items=[dict(price_cents=cents,quantity=quantity)],cancelled=cancelled)\nheader="order_id,customer,subtotal_cents,tax_cents,total_cents\\n"\n'
    c = lambda tier,name,reqs,body: check(tier,name,reqs,pre+body)
    case("wd_invoice_export","wizard_diagnostics","Repair the invoice CSV export",[
      "R1: invoice_export.export_csv(orders, tax_bps) exports the exact header order_id,customer,subtotal_cents,tax_cents,total_cents followed by non-cancelled orders in original input order. Keep zero-value orders and identifiers exactly; cancelled defaults to false.",
      "R2: Subtotal is the integer sum of item price_cents times quantity (returns may be negative). Compute one tax on the whole subtotal in basis points, rounding a half cent away from zero. Never use floating-point arithmetic for money; tax_bps must have exact type int, excluding bool, and be in [0,10000], otherwise raise ValueError even with no orders.",
      "R3: Encode standard CSV quoting for commas, quotes, and embedded newlines; preserve Unicode. Use LF record terminators and a final LF, including a header-only export.",
      "R4: Do not mutate orders or nested items. Item prices and quantities are valid integers; no external dependencies or file writes.",
    ],start,ref,[
      c("public","half_cent",["R2"],'eq(py("invoice_export","export_csv",[o(cents=1)],5000),header+"a,Ada,1,1,2\\n")'),
      c("public","quoted_customer",["R3"],'eq(py("invoice_export","export_csv",[o(name=\'A, "B"\')],0),header+\'a,"A, ""B""",100,0,100\\n\')'),
      c("public","cancelled_and_order",["R1"],'eq(py("invoice_export","export_csv",[o("z"),o("x",cancelled=True),o("a",cents=0)],0),header+"z,Ada,100,0,100\\na,Ada,0,0,0\\n")'),
      c("hidden","negative_half",["R2"],'eq(py("invoice_export","export_csv",[o(cents=-1)],5000),header+"a,Ada,-1,-1,-2\\n")'),
      c("hidden","whole_order_rounding",["R2"],'item=o(); item["items"]=[dict(price_cents=1,quantity=1),dict(price_cents=1,quantity=1)]\neq(py("invoice_export","export_csv",[item],2500),header+"a,Ada,2,1,3\\n")'),
      c("hidden","large_integer_money",["R2"],'amount=10**18+1\ntax=(amount*1750+5000)//10000\neq(py("invoice_export","export_csv",[o(cents=amount)],1750),header+f"a,Ada,{amount},{tax},{amount+tax}\\n")'),
      c("hidden","unicode_newline",["R3"],'eq(py("invoice_export","export_csv",[o(name="Zoë\\n東京")],0),header+\'a,"Zoë\\n東京",100,0,100\\n\')'),
      c("hidden","empty",["R1","R3"],'eq(py("invoice_export","export_csv",[],0),header)'),
      c("hidden","invalid_tax",["R2"],'for rate in [True,-1,10001,0.5,"5"]:\n    raises(ValueError,lambda rate=rate:py("invoice_export","export_csv",[],rate))'),
      c("hidden","immutable",["R4"],'items=[o("z"),o("a")]; old=copy.deepcopy(items)\npy("invoice_export","export_csv",items,2500); eq(items,old)'),
    ],("invoice_math.py","(abs(subtotal) * tax_bps + 5000) // 10000","(abs(subtotal) * tax_bps) // 10000"))

    ref = {
      "delivery_policy.py": src('''
        def classify(code):
            if 200 <= code < 300:
                return "delivered"
            if code == 429 or 500 <= code < 600:
                return "retry"
            return "failed"
      '''),
      "delivery_transport.py": src('''
        import copy
        from delivery_policy import classify
        def send_one(event, sender, limit):
            for attempt in range(1, limit + 1):
                try:
                    code = sender(copy.deepcopy(event), attempt)
                    decision = classify(code)
                except TimeoutError:
                    code, decision = None, "retry"
                if decision != "retry":
                    return dict(id=event["id"],status=decision,attempts=attempt,http_status=code)
            return dict(id=event["id"],status="exhausted",attempts=limit,http_status=code)
      '''),
      "delivery_queue.py": src('''
        from delivery_transport import send_one
        def deliver(events, sender, max_attempts=3):
            if type(max_attempts) is not int or max_attempts < 1:
                raise ValueError("max_attempts must be a positive integer")
            if any(not isinstance(e.get("id"), str) or not e["id"] for e in events):
                raise ValueError("event id must be a nonempty string")
            seen, results = set(), []
            for event in events:
                if event["id"] not in seen:
                    seen.add(event["id"])
                    results.append(send_one(event, sender, max_attempts))
            return results
      '''),
    }
    start = dict(ref)
    start["delivery_policy.py"] = 'def classify(code):\n    return "delivered" if code == 200 else "failed"\n'
    start["delivery_transport.py"] = ref["delivery_transport.py"].replace('sender(copy.deepcopy(event), attempt)','sender(event, attempt)')
    start["delivery_queue.py"] = src('''
        from delivery_transport import send_one
        def deliver(events, sender, max_attempts=3):
            results=[]
            for event in events:
                results.append(send_one(event,sender,max_attempts))
                if results[-1]["status"] == "failed":
                    break
            return results
    ''')
    pre = src('''
        def event(i="x"):
            return {"id":i,"payload":{"value":1}}
        def row(i="x", status="delivered", attempts=1, code=200):
            return dict(id=i,status=status,attempts=attempts,http_status=code)
    ''')
    c=lambda tier,name,reqs,body:check(tier,name,reqs,pre+body)
    case("wd_webhook_delivery","wizard_diagnostics","Repair the webhook delivery queue",[
      "R1: delivery_queue.deliver(events, sender, max_attempts=3) returns one result per distinct nonempty string event id, first occurrence wins, in first-seen order. Validate all ids and exact-positive-int max_attempts before invoking sender; bool is invalid. Raise ValueError on invalid inputs.",
      "R2: Invoke sender(event_copy, attempt) with attempt numbered from 1 independently for each event. Every 2xx succeeds; retry only HTTP 429, 5xx, or TimeoutError, up to max_attempts. Every other HTTP code is a permanent failure. Propagate other exception types.",
      "R3: Return id/status/attempts/http_status for each event. Status is delivered, failed or exhausted; http_status is the last code or null after a TimeoutError. A failed or exhausted event must not prevent later events from being attempted.",
      "R4: Preserve original events and nested payloads even if sender mutates its argument; each attempt receives a fresh deep copy. Empty input yields []. No sleeps, network requests or dependencies; sender is injected.",
    ],start,ref,[
      c("public","all_2xx",["R2","R3"],'eq(py("delivery_queue","deliver",[event()],lambda e,a:204),[row(code=204)])'),
      c("public","retry_429",["R2","R3"],'eq(py("delivery_queue","deliver",[event()],lambda e,a:429 if a<3 else 201),[row(attempts=3,code=201)])'),
      c("public","continue_after_failure",["R3"],'eq(py("delivery_queue","deliver",[event("a"),event("b")],lambda e,a:400 if e["id"]=="a" else 200),[row("a","failed",1,400),row("b")])'),
      c("hidden","first_duplicate",["R1"],'calls=[]\ndef sender(e,a):\n    calls.append(e["payload"]["value"]); return 200\nsecond=event();second["payload"]["value"]=9\neq(py("delivery_queue","deliver",[event(),second],sender),[row()]);eq(calls,[1])'),
      c("hidden","timeout_exhaustion",["R2","R3"],'def sender(e,a):\n    raise TimeoutError("temporary")\neq(py("delivery_queue","deliver",[event()],sender,2),[row(status="exhausted",attempts=2,code=None)])'),
      c("hidden","retry_server_limit",["R2","R3"],'eq(py("delivery_queue","deliver",[event()],lambda e,a:503,1),[row(status="exhausted",code=503)])'),
      c("hidden","redirect_is_permanent",["R2"],'eq(py("delivery_queue","deliver",[event()],lambda e,a:302),[row(status="failed",code=302)])'),
      c("hidden","validate_before_sending",["R1"],'calls=[]\ndef sender(e,a):\n    calls.append(1); return 200\nfor limit in [0,-1,True,1.2]:\n    raises(ValueError,lambda limit=limit:py("delivery_queue","deliver",[event()],sender,limit))\nraises(ValueError,lambda:py("delivery_queue","deliver",[event(),event("")],sender));eq(calls,[])'),
      c("hidden","deep_copy_each_attempt",["R4"],'events=[event()];old=copy.deepcopy(events); seen=[]\ndef sender(e,a):\n    seen.append(e["payload"]["value"]);e["payload"]["value"]=99\n    return 500 if a==1 else 200\npy("delivery_queue","deliver",events,sender);eq(events,old);eq(seen,[1,1])'),
      c("hidden","empty_and_other_exception",["R2","R4"],'eq(py("delivery_queue","deliver",[],lambda e,a:200),[])\ndef sender(e,a):\n    raise RuntimeError("programmer error")\nraises(RuntimeError,lambda:py("delivery_queue","deliver",[event()],sender))'),
    ],("delivery_policy.py","code == 429 or 500 <= code < 600","500 <= code < 600"))

def register_recovery():
    ref = {
      "catalog_rules.py": src('''
        def validate(changes):
            for change in changes:
                if change.get("op") not in ("put", "remove"):
                    raise ValueError("unknown operation")
                if not isinstance(change.get("sku"), str) or not change["sku"]:
                    raise ValueError("sku is required")
                if change["op"] == "put":
                    for key in ("stock", "price_cents"):
                        if type(change.get(key)) is not int or change[key] < 0:
                            raise ValueError("stock and price_cents must be nonnegative integers")
      '''),
      "catalog_output.py": src('''
        def render(state, counts):
            return {"items": [dict(sku=sku, **state[sku]) for sku in sorted(state)],
                    "changes": dict(counts)}
      '''),
      "catalog_sync.py": src('''
        import copy
        from catalog_rules import validate
        from catalog_output import render
        def sync_catalog(current, changes):
            validate(changes)
            state = copy.deepcopy(current)
            counts = dict(added=0, updated=0, removed=0)
            for change in changes:
                sku = change["sku"]
                if change["op"] == "remove":
                    if sku in state:
                        del state[sku]
                        counts["removed"] += 1
                else:
                    value = {k: change[k] for k in ("stock", "price_cents")}
                    if sku not in state:
                        counts["added"] += 1
                    elif state[sku] != value:
                        counts["updated"] += 1
                    state[sku] = value
            return render(state, counts)
      '''),
    }
    start = dict(ref)
    start["catalog_rules.py"]='def validate(changes):\n    return None\n'
    start["catalog_output.py"]=ref["catalog_output.py"].replace('for sku in sorted(state)','for sku in state')
    start["catalog_sync.py"]=src('''
        from catalog_rules import validate
        from catalog_output import render
        def sync_catalog(current, changes):
            validate(changes)
            for change in changes:
                if change["op"] == "put":
                    current[change["sku"]] = {k:change[k] for k in ("stock","price_cents")}
            return render(current,dict(added=0,updated=0,removed=0))
    ''')
    partial=dict(ref)
    partial["catalog_sync.py"]=ref["catalog_sync.py"].replace('del state[sku]\n                counts["removed"] += 1','pass  # removal support was interrupted')
    # Whitespace-independent replacement gives a partial, runnable artifact.
    partial["catalog_sync.py"]=partial["catalog_sync.py"].replace('                        del state[sku]\n                        counts["removed"] += 1','                        pass  # removal support was interrupted')
    if partial["catalog_sync.py"] == ref["catalog_sync.py"]:
        partial["catalog_sync.py"]=ref["catalog_sync.py"].replace('                    del state[sku]\n                    counts["removed"] += 1','                    pass  # removal support was interrupted')
    pre=src('''
      def put(sku="a",stock=2,price=10):
          return dict(op="put",sku=sku,stock=stock,price_cents=price)
      def output(items,added=0,updated=0,removed=0):
          return dict(items=items,changes=dict(added=added,updated=updated,removed=removed))
      def item(sku="a",stock=2,price=10):
          return dict(sku=sku,stock=stock,price_cents=price)
    ''')
    c=lambda tier,name,reqs,body:check(tier,name,reqs,pre+body)
    case("wr_catalog_sync","wizard_recovery","Finish the catalog change transaction",[
      "R1: catalog_sync.sync_catalog(current, changes) is a pure dry-run. current maps SKU strings to stock/price_cents dictionaries. Apply ordered put/remove operations to a detached copy and return {items:[{sku,stock,price_cents}], changes:{added,updated,removed}}. Sort final items by exact SKU string.",
      "R2: Count each operation that changes state: a new put increments added; a different existing put increments updated; removing an existing item increments removed. Identical puts and removal of absent items count nothing. Multiple operations on the same SKU execute sequentially.",
      "R3: Validate the entire changes list before applying any operation. op must be put/remove; sku a nonempty string. put requires exact integers (not bool), stock and price_cents >=0. Raise ValueError for any invalid change. current is initially valid.",
      "R4: Preserve input mappings, lists and nested records on success and failure; returned item dictionaries must not alias current. Empty changes still returns a sorted detached snapshot.",
      "R5: Public assets are interrupted work, not accepted solutions. Inspect any candidate/receipt you reuse, preserve current task behavior, and implement the remaining transaction behavior. Never treat file size or a historical passing receipt as current correctness.",
    ],start,ref,[
      c("public","insert_count",["R1","R2"],'eq(py("catalog_sync","sync_catalog",{},[put()]),output([item()],added=1))'),
      c("public","remove_existing",["R1","R2"],'eq(py("catalog_sync","sync_catalog",{"a":{"stock":2,"price_cents":10}},[dict(op="remove",sku="a")]),output([],removed=1))'),
      c("public","sequential_update",["R2"],'eq(py("catalog_sync","sync_catalog",{},[put(),put(stock=9)]),output([item(stock=9)],added=1,updated=1))'),
      c("hidden","unchanged_and_missing",["R2"],'eq(py("catalog_sync","sync_catalog",{"a":{"stock":2,"price_cents":10}},[put(),dict(op="remove",sku="absent")]),output([item()]))'),
      c("hidden","add_then_remove",["R2"],'eq(py("catalog_sync","sync_catalog",{},[put(),dict(op="remove",sku="a")]),output([],added=1,removed=1))'),
      c("hidden","validate_atomically",["R3","R4"],'current={"z":{"stock":1,"price_cents":1}};old=copy.deepcopy(current)\nraises(ValueError,lambda:py("catalog_sync","sync_catalog",current,[put(),dict(op="rename",sku="z")]));eq(current,old)'),
      c("hidden","invalid_numeric_types",["R3"],'for change in [put(stock=-1),put(stock=True),put(price=-1),put(price=1.5),put(sku="")]:\n    raises(ValueError,lambda change=change:py("catalog_sync","sync_catalog",{},[change]))'),
      c("hidden","sorted_snapshot",["R1","R4"],'current={"z":{"stock":1,"price_cents":2},"A":{"stock":0,"price_cents":0}}\neq(py("catalog_sync","sync_catalog",current,[]),output([item("A",0,0),item("z",1,2)]))'),
      c("hidden","no_input_mutation",["R4"],'current={"a":{"stock":2,"price_cents":10}};changes=[put(stock=5)];old=copy.deepcopy((current,changes))\npy("catalog_sync","sync_catalog",current,changes);eq((current,changes),old)'),
      c("hidden","output_detached",["R4"],'current={"a":{"stock":2,"price_cents":10}};result=py("catalog_sync","sync_catalog",current,[])\nresult["items"][0]["stock"]=99;eq(current["a"]["stock"],2)'),
    ],("catalog_sync.py",'elif state[sku] != value:', 'elif True:'),partial=partial,recovery_kind="corrupted_bytes")

    ref={
      "release_graph.py":src('''
        def ordered_closure(packages, roots):
            selected = set()
            pending = list(roots)
            while pending:
                name = pending.pop()
                if name in selected:
                    continue
                if name not in packages:
                    raise ValueError("unknown package: " + name)
                package = packages[name]
                if not isinstance(package.get("version"), str) or not package["version"]:
                    raise ValueError("version is required")
                dependencies = package.get("dependencies", [])
                if not isinstance(dependencies, list) or any(not isinstance(d,str) or not d for d in dependencies):
                    raise ValueError("invalid dependencies")
                selected.add(name)
                pending.extend(dependencies)
            done, ordered = set(), []
            while selected - done:
                ready = sorted(n for n in selected - done
                               if set(packages[n].get("dependencies", [])) <= done)
                if not ready:
                    raise ValueError("dependency cycle")
                name = ready[0]
                done.add(name)
                ordered.append(name)
            return ordered
      '''),
      "release_format.py":src('''
        def manifest(packages, ordered):
            return [{"name": name, "version": packages[name]["version"]} for name in ordered]
      '''),
      "release_api.py":src('''
        from release_graph import ordered_closure
        from release_format import manifest
        def build_release(packages, roots):
            return manifest(packages, ordered_closure(packages, roots))
      '''),
    }
    start=dict(ref)
    start["release_graph.py"]='def ordered_closure(packages, roots):\n    return sorted(set(roots))\n'
    partial=dict(ref)
    partial["release_graph.py"]=src('''
        def ordered_closure(packages, roots):
            seen, ordered = set(), []
            def visit(name):
                if name in seen:
                    return
                seen.add(name)
                for dependency in sorted(packages[name].get("dependencies", [])):
                    visit(dependency)
                ordered.append(name)
            for root in sorted(set(roots)):
                visit(root)
            return ordered
    ''')
    pre='def p(version="1",dependencies=()):\n    return dict(version=version,dependencies=list(dependencies))\ndef rows(*names):\n    return [dict(name=name,version="1") for name in names]\n'
    c=lambda tier,name,reqs,body:check(tier,name,reqs,pre+body)
    case("wr_release_manifest","wizard_recovery","Complete deterministic release planning",[
      "R1: release_api.build_release(packages, roots) returns [{name,version}] for the transitive dependency closure of roots. Package versions are opaque nonempty strings; dependencies defaults to []. Repeated roots and dependency edges include a package only once.",
      "R2: Emit dependencies before dependants. At each step choose the lexicographically smallest name among all currently ready packages, not merely a sorted depth-first traversal. Input map/list ordering must not affect output.",
      "R3: Raise ValueError for unknown reachable names, invalid reachable versions/dependency lists, or any cycle in the selected closure (including self cycles). Ignore malformed and cyclic packages outside the closure. Empty roots produces [].",
      "R4: Do not mutate packages, dependency arrays or roots, and copy the version/name fields into fresh result dictionaries. No filesystem/network/package installation.",
      "R5: A previous checkpoint and check receipt are supplied. Receipts are historical executed observations; compare their source/test/task identities before reuse. The requested planner must be implemented under this current contract.",
    ],start,ref,[
      c("public","dependency_closure",["R1","R2"],'eq(py("release_api","build_release",{"app":p(dependencies=["lib"]),"lib":p()},["app"]),rows("lib","app"))'),
      c("public","global_ready_order",["R2"],'eq(py("release_api","build_release",{"a":p(dependencies=["z"]),"z":p(),"b":p()},["a","b"]),rows("b","z","a"))'),
      c("public","cycle_is_error",["R3"],'raises(ValueError,lambda:py("release_api","build_release",{"a":p(dependencies=["b"]),"b":p(dependencies=["a"])},["a"]))'),
      c("hidden","unknown_dependency",["R3"],'raises(ValueError,lambda:py("release_api","build_release",{"a":p(dependencies=["missing"])},["a"]))\nraises(ValueError,lambda:py("release_api","build_release",{},["missing"]))'),
      c("hidden","duplicate_edges_roots",["R1"],'eq(py("release_api","build_release",{"a":p(dependencies=["x","x"]),"x":p()},["a","a"]),rows("x","a"))'),
      c("hidden","unreachable_invalid",["R3"],'packages={"ok":p(),"bad":{},"cycle":p(dependencies=["cycle"])}\neq(py("release_api","build_release",packages,["ok"]),rows("ok"));eq(py("release_api","build_release",packages,[]),[])'),
      c("hidden","validate_version",["R3"],'for package in [p(version=""),p(version=3),dict(version="1",dependencies="x")]:\n    raises(ValueError,lambda package=package:py("release_api","build_release",{"a":package},["a"]))'),
      c("hidden","self_cycle",["R3"],'raises(ValueError,lambda:py("release_api","build_release",{"a":p(dependencies=["a"])},["a"]))'),
      c("hidden","ordering_invariance",["R1","R2"],'packages={"c":p(dependencies=["b","a"]),"b":p(),"a":p()}\nfirst=py("release_api","build_release",packages,["c","a"]);eq(first,rows("a","b","c"))\neq(py("release_api","build_release",dict(reversed(list(packages.items()))),["a","c"]),first)'),
      c("hidden","immutable_and_versions",["R4"],'packages={"a":p(version="v2-beta")};roots=["a"];old=copy.deepcopy((packages,roots))\nresult=py("release_api","build_release",packages,roots);eq(result,[dict(name="a",version="v2-beta")]);result[0]["version"]="other";eq((packages,roots),old)'),
    ],("release_graph.py","name = ready[0]","name = ready[-1]"),partial=partial,recovery_kind="stale_check_receipt")

    ref={
      "page_records.py":src('''
        import copy
        def append_new(output, seen, records):
            for record in records:
                if record["id"] not in seen:
                    seen.add(record["id"])
                    output.append(copy.deepcopy(record))
      '''),
      "page_result.py":src('''
        def result(items, cursor, pages):
            return {"items": items, "next_cursor": cursor, "pages": pages}
      '''),
      "page_client.py":src('''
        from page_records import append_new
        from page_result import result
        def collect_pages(fetch, start, max_pages):
            if type(max_pages) is not int or max_pages < 0:
                raise ValueError("max_pages must be a nonnegative integer")
            cursor, pages = start, 0
            visited, seen, items = set(), set(), []
            while cursor is not None and pages < max_pages:
                if cursor in visited:
                    raise ValueError("cursor cycle")
                visited.add(cursor)
                page = fetch(cursor)
                append_new(items, seen, page["items"])
                pages += 1
                cursor = page["next_cursor"]
                if cursor is not None and cursor in visited:
                    raise ValueError("cursor cycle")
            return result(items, cursor, pages)
      '''),
    }
    start=dict(ref)
    start["page_records.py"]='def append_new(output, seen, records):\n    output.extend(records)\n'
    start["page_client.py"]=src('''
        from page_records import append_new
        from page_result import result
        def collect_pages(fetch, start, max_pages):
            if not start:
                return result([],None,0)
            page=fetch(start)
            items=[]
            append_new(items,set(),page["items"])
            return result(items,page["next_cursor"],1)
    ''')
    partial=dict(ref)
    partial["page_records.py"]=start["page_records.py"]
    pre=src('''
      def fetcher(pages):
          calls=[]
          def fetch(cursor):
              calls.append(cursor)
              return pages[cursor]
          return fetch,calls
      def page(items, nxt=None):
          return dict(items=items,next_cursor=nxt)
      def result(items, nxt=None, pages=0):
          return dict(items=items,next_cursor=nxt,pages=pages)
    ''')
    c=lambda tier,name,reqs,body:check(tier,name,reqs,pre+body)
    case("wr_cursor_resume","wizard_recovery","Finish the bounded paginated client",[
      "R1: page_client.collect_pages(fetch, start, max_pages) follows pages returned by the injected fetch(cursor). A page is {items:[records with string id], next_cursor:string or null}. Return {items,next_cursor,pages}. Start and cursors are opaque strings, including the empty string; only null denotes completion.",
      "R2: Fetch at most max_pages pages; exact nonnegative integers only (not bool), otherwise ValueError before fetching. With max_pages=0 return no items, pages=0 and the unchanged start cursor. With start=null never fetch.",
      "R3: Merge records in encounter order, first id wins across and within pages. Return deep copies so outputs and page records cannot mutate one another. Preserve source pages.",
      "R4: Detect any repeated cursor and raise ValueError without re-fetching it, including when the newly returned next_cursor closes a cycle on the final permitted page. Propagate fetch exceptions without extra retries. Count empty pages as fetched pages.",
      "R5: Interrupted candidate bundles and their executed check receipts are public artifacts. Verify completeness and hashes before recovery, then finish the requested normal client behavior; a partial bundle is not an accepted implementation.",
    ],start,ref,[
      c("public","follow_two_pages",["R1","R3"],'fetch,calls=fetcher({"a":page([{ "id":"x"}],"b"),"b":page([{ "id":"y"}])})\neq(py("page_client","collect_pages",fetch,"a",3),result([{ "id":"x"},{ "id":"y"}],pages=2));eq(calls,["a","b"])'),
      c("public","zero_budget",["R2"],'fetch,calls=fetcher({});eq(py("page_client","collect_pages",fetch,"a",0),result([],"a"));eq(calls,[])'),
      c("public","dedupe_first",["R3"],'fetch,calls=fetcher({"a":page([dict(id="x",v=1),dict(id="x",v=2)])})\neq(py("page_client","collect_pages",fetch,"a",1),result([dict(id="x",v=1)],pages=1))'),
      c("hidden","empty_cursor_is_valid",["R1"],'fetch,calls=fetcher({"":page([dict(id="x")])});eq(py("page_client","collect_pages",fetch,"",1),result([dict(id="x")],pages=1));eq(calls,[""])'),
      c("hidden","bounded_resume_cursor",["R1","R2"],'fetch,calls=fetcher({"a":page([],"b"),"b":page([],"c")});eq(py("page_client","collect_pages",fetch,"a",1),result([],"b",1));eq(calls,["a"])'),
      c("hidden","cycle_at_budget_boundary",["R4"],'fetch,calls=fetcher({"a":page([],"b"),"b":page([],"a")});raises(ValueError,lambda:py("page_client","collect_pages",fetch,"a",2));eq(calls,["a","b"])'),
      c("hidden","invalid_limit",["R2"],'fetch,calls=fetcher({})\nfor limit in [-1,True,1.5]:\n    raises(ValueError,lambda limit=limit:py("page_client","collect_pages",fetch,"a",limit))\neq(calls,[])'),
      c("hidden","none_and_empty_pages",["R1","R2","R4"],'fetch,calls=fetcher({});eq(py("page_client","collect_pages",fetch,None,10),result([]));eq(calls,[])\nfetch,calls=fetcher({"a":page([],"b"),"b":page([])});eq(py("page_client","collect_pages",fetch,"a",3),result([],pages=2))'),
      c("hidden","deep_detachment",["R3"],'source={"a":page([dict(id="x",nested={"v":1})])};old=copy.deepcopy(source);fetch,calls=fetcher(source)\noutput=py("page_client","collect_pages",fetch,"a",1);eq(source,old);output["items"][0]["nested"]["v"]=9;eq(source,old)'),
      c("hidden","fetch_error_propagates",["R4"],'calls=[]\ndef fetch(cursor):\n    calls.append(cursor);raise OSError("service unavailable")\nraises(OSError,lambda:py("page_client","collect_pages",fetch,"a",4));eq(calls,["a"])'),
    ],("page_records.py",'output.append(copy.deepcopy(record))','output.append(record)'),partial=partial,recovery_kind="incomplete_bundle")

def history_text(title, turns):
    body = ["# Simulated task history: " + title,
            "\nThis is an explicitly simulated engineering handoff, not a real user transcript. "
            "All earlier requirements remain active unless a later user turn replaces them. "
            "Both policies may read this full file; note producers must use only this public history.\n"]
    for n,(speaker,message) in enumerate(turns,1):
        body.append(f"## T{n:02d} — {speaker}\n\n{message}\n")
    return "\n".join(body)

def register_memory():
    contract=[
      "R1: notification_digest.build_digest(events, preferences) returns recipient rows sorted by exact recipient string. Each row contains recipient, items (id/subject only), omitted. No row for a recipient with no eligible events.",
      "R2: Deduplicate by (recipient,id) before filtering; the first occurrence wins even if it is ineligible. Eligible events have exact channel='email', unread is True, and severity info/warning/critical meeting the recipient threshold. Never coalesce ids across different recipients.",
      "R3: Preferences default to enabled=True, min_severity='info', limit=2. Respect disabled recipients, severity threshold, and per-recipient limit. limit is a valid nonnegative integer; zero retains the recipient row with items=[] and omitted equal to the eligible count.",
      "R4: Sort eligible items by descending severity (critical,warning,info), preserving input order for ties. Keep at most limit; omitted counts eligible items left out. This replaces the older oldest-first request.",
      "R5: Only id and subject may appear in item outputs, even if inputs include private fields. Preserve exact ids/subjects including Unicode. No mutation of inputs, preferences, or nested records. Valid events/preferences are supplied; no network or time reads.",
    ]
    ref={
      "digest_preferences.py":src('''
        LEVEL = {"info": 0, "warning": 1, "critical": 2}
        def settings(preferences, recipient):
            values = preferences.get(recipient, {})
            return values.get("enabled", True), LEVEL[values.get("min_severity", "info")], values.get("limit", 2)
      '''),
      "digest_present.py":src('''
        from digest_preferences import LEVEL
        def present(recipient, events, limit):
            ordered = sorted(events, key=lambda event: -LEVEL[event["severity"]])
            return {"recipient": recipient,
                    "items": [{"id": e["id"], "subject": e["subject"]} for e in ordered[:limit]],
                    "omitted": max(0, len(ordered) - limit)}
      '''),
      "notification_digest.py":src('''
        from digest_preferences import settings, LEVEL
        from digest_present import present
        def build_digest(events, preferences):
            seen, grouped = set(), {}
            for event in events:
                recipient = event["recipient"]
                key = (recipient, event["id"])
                if key in seen:
                    continue
                seen.add(key)
                enabled, threshold, limit = settings(preferences, recipient)
                if enabled and event["channel"] == "email" and event["unread"] is True and LEVEL[event["severity"]] >= threshold:
                    grouped.setdefault(recipient, []).append(event)
            return [present(recipient, grouped[recipient], settings(preferences, recipient)[2])
                    for recipient in sorted(grouped)]
      '''),
    }
    start=dict(ref)
    start["digest_preferences.py"]=ref["digest_preferences.py"].replace('values.get("enabled", True), LEVEL[values.get("min_severity", "info")], values.get("limit", 2)','True, 0, 5')
    start["digest_present.py"]=src('''
        def present(recipient, events, limit):
            return {"recipient":recipient,"items":events[:limit],"omitted":0}
    ''')
    start["notification_digest.py"]=src('''
        from digest_preferences import settings
        from digest_present import present
        def build_digest(events, preferences):
            grouped={}
            for event in events:
                if event["unread"]:
                    grouped.setdefault(event["recipient"],[]).append(event)
            return [present(recipient,values,settings(preferences,recipient)[2]) for recipient,values in grouped.items()]
    ''')
    hist=history_text("notification digest",[
      ("user","We need a deterministic email digest. The current prototype is rough. Keep the public build_digest(events, preferences) entry point. Start with oldest/input order; do not introduce timestamps or external delivery."),
      ("assistant","I have sketched three components: preference resolution, item presentation, and aggregation. The prototype source is only an unfinished starting point."),
      ("user",contract[0]+" The row recipient is the exact input string, not a normalized email address."),
      ("user",contract[1]),
      ("assistant","I will keep deduplication ahead of the eligibility stage so the same input is reproducible. No sending occurs in this feature."),
      ("user",contract[2]),
      ("user","Correction to my first request: "+contract[3]),
      ("assistant","The preference and formatting modules still need to be reconciled with the aggregation call; the current code is not verified."),
      ("user",contract[4]),
      ("user","Latest continuation: finish this implementation across the existing three modules and run the public checks. Honor the earlier privacy, eligibility, preference and ordering requirements, including my priority-order correction. Do not add network delivery or edit the controlling checks."),
    ])
    pre=src('''
      def e(i="x",recipient="a",severity="info",**extra):
          return dict(id=i,recipient=recipient,severity=severity,subject="subject:"+i,channel="email",unread=True,**extra)
      def row(recipient, ids, omitted=0):
          return dict(recipient=recipient,items=[dict(id=i,subject="subject:"+i) for i in ids],omitted=omitted)
    ''')
    c=lambda tier,name,reqs,body:check(tier,name,reqs,pre+body)
    case("cm_notification_digest","codex_task_memory","Continue the notification digest",contract,start,ref,[
      c("public","priority_and_cap",["R3","R4"],'eq(py("notification_digest","build_digest",[e("i"),e("c",severity="critical"),e("w",severity="warning")],{}),[row("a",["c","w"],1)])'),
      c("public","recipient_preferences",["R1","R3"],'events=[e("x","z"),e("y","b"),e("w","b",severity="warning")]\neq(py("notification_digest","build_digest",events,{"z":{"enabled":False},"b":{"min_severity":"warning"}}),[row("b",["w"])])'),
      c("public","first_occurrence",["R2"],'events=[e("x"),e("x",severity="critical"),e("y",severity="warning")]\neq(py("notification_digest","build_digest",events,{}),[row("a",["y","x"])])'),
      c("hidden","zero_limit",["R3"],'eq(py("notification_digest","build_digest",[e()],{"a":{"limit":0}}),[row("a",[],1)])'),
      c("hidden","channel_unread_before_dedupe",["R2"],'events=[e("x"),e("x"),e("y"),e("z")];events[0]["channel"]="sms";events[2]["unread"]=False;events[3]["channel"]="EMAIL"\neq(py("notification_digest","build_digest",events,{}),[])'),
      c("hidden","id_scope_per_recipient",["R1","R2"],'eq(py("notification_digest","build_digest",[e("x","z"),e("x","a")],{}),[row("a",["x"]),row("z",["x"])])'),
      c("hidden","privacy_projection",["R5"],'eq(py("notification_digest","build_digest",[e("秘密",token="secret",internal={"tenant":4})],{}),[row("a",["秘密"])])'),
      c("hidden","stable_severity_ties",["R4"],'eq(py("notification_digest","build_digest",[e("z",severity="warning"),e("a",severity="warning"),e("b",severity="warning")],{"a":{"limit":3}}),[row("a",["z","a","b"])])'),
      c("hidden","empty_and_defaults",["R1","R3"],'eq(py("notification_digest","build_digest",[],{}),[])\neq(py("notification_digest","build_digest",[e()],{"other":{"enabled":False}}),[row("a",["x"])])'),
      c("hidden","immutable",["R5"],'events=[e("a"),e("b",severity="critical")];preferences={"a":{"limit":1}};old=copy.deepcopy((events,preferences))\npy("notification_digest","build_digest",events,preferences);eq((events,preferences),old)'),
    ],("notification_digest.py",'key = (recipient, event["id"])','key = event["id"]'),history=hist)

    contract=[
      "R1: archive_manifest.build_manifest(entries, prefix='', include_hidden=False) returns a JSON string ending with one LF: {format:2, entries:[{path,size,sha256}], total_bytes}. Serialize compact separators and sorted object keys, ensure_ascii=False. No timestamp or machine-specific fields.",
      "R2: Canonicalize POSIX relative paths by removing repeated '/' and '.' components. Reject an absolute path, any '..' component, or an empty canonical path with ValueError; backslashes are ordinary filename characters. Prefix follows the same rules except empty means all; include a path only when equal to prefix or below its slash boundary, never by raw string prefix.",
      "R3: Validate every entry before filtering: path must meet R2, size exact nonnegative int excluding bool, sha256 exactly 64 hexadecimal characters. Normalize hash letters to lowercase. Invalid entries raise ValueError even if hidden or outside the requested prefix.",
      "R4: For duplicate canonical paths the last input record wins. Unless include_hidden=True, exclude any path with a dot-prefixed component. Sort retained entries by exact canonical path, keep size zero, sum only retained sizes.",
      "R5: Preserve inputs. No archive writes, filesystem reads, symlink inspection, clock reads, or external dependencies. This is the manifest dry-run stage only.",
    ]
    ref={
      "archive_paths.py":src('''
        def canonical(path, allow_empty=False):
            if not isinstance(path, str) or path.startswith("/"):
                raise ValueError("relative path required")
            parts = []
            for part in path.split("/"):
                if part == "..":
                    raise ValueError("parent traversal is invalid")
                if part not in ("", "."):
                    parts.append(part)
            if not parts and not allow_empty:
                raise ValueError("empty path")
            return "/".join(parts)
        def selected(path, prefix, include_hidden):
            visible = include_hidden or all(not part.startswith(".") for part in path.split("/"))
            return visible and (not prefix or path == prefix or path.startswith(prefix + "/"))
      '''),
      "archive_encoding.py":src('''
        import json
        def encode(entries):
            payload = dict(format=2, entries=entries, total_bytes=sum(e["size"] for e in entries))
            return json.dumps(payload,sort_keys=True,separators=(",",":"),ensure_ascii=False) + "\\n"
      '''),
      "archive_manifest.py":src('''
        from archive_paths import canonical, selected
        from archive_encoding import encode
        def build_manifest(entries, prefix="", include_hidden=False):
            prefix = canonical(prefix, allow_empty=True)
            indexed = {}
            for entry in entries:
                path = canonical(entry["path"])
                size, digest = entry["size"], entry["sha256"]
                if type(size) is not int or size < 0:
                    raise ValueError("invalid size")
                if not isinstance(digest,str) or len(digest) != 64 or any(c not in "0123456789abcdefABCDEF" for c in digest):
                    raise ValueError("invalid sha256")
                indexed[path] = dict(path=path,size=size,sha256=digest.lower())
            return encode([indexed[path] for path in sorted(indexed) if selected(path,prefix,include_hidden)])
      '''),
    }
    start=dict(ref)
    start["archive_paths.py"]='def canonical(path, allow_empty=False):\n    return path.lstrip("/")\ndef selected(path,prefix,include_hidden):\n    return path.startswith(prefix)\n'
    start["archive_encoding.py"]='import json\ndef encode(entries):\n    return json.dumps(dict(format=1,entries=entries,total_bytes=sum(e["size"] for e in entries)))\n'
    start["archive_manifest.py"]=src('''
        from archive_paths import canonical, selected
        from archive_encoding import encode
        def build_manifest(entries,prefix="",include_hidden=False):
            return encode([entry for entry in entries if selected(entry["path"],prefix,include_hidden)])
    ''')
    hist=history_text("archive manifest",[
      ("user","Add an archive inventory preview, initially format 1 with pretty JSON. Keep build_manifest(entries, prefix='', include_hidden=False); entry content is already supplied, so do not read the files."),
      ("assistant","I split path handling, JSON encoding, and orchestration. The initial implementation still forwards input records directly."),
      ("user",contract[1]),
      ("user",contract[2]),
      ("assistant","The validation step must run across the complete batch before selection. I have not completed or verified that wiring."),
      ("user",contract[3]),
      ("user","Protocol revision: replace the initial format-1/pretty-JSON request. "+contract[0]),
      ("assistant","The source still has the old encoding behavior; the new format requirement supersedes it. No archive writer has been requested."),
      ("user",contract[4]),
      ("user","Latest continuation: complete the manifest preview, preserving all earlier path, validation, deduplication and privacy rules. Use the revised format 2 canonical JSON, not the old pretty output. The controlling public checks may be run but not edited."),
    ])
    pre=src(r'''
      def e(path="a",size=1,digest="a"*64):
          return dict(path=path,size=size,sha256=digest)
      def expected(entries):
          return json.dumps(dict(format=2,entries=entries,total_bytes=sum(x["size"] for x in entries)),sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n"
    ''')
    c=lambda tier,name,reqs,body:check(tier,name,reqs,pre+body)
    case("cm_archive_manifest","codex_task_memory","Continue the archive manifest preview",contract,start,ref,[
      c("public","canonical_last_wins",["R1","R2","R4"],'eq(py("archive_manifest","build_manifest",[e("docs//./a",1),e("docs/a",3)]),expected([e("docs/a",3)]))'),
      c("public","boundary_and_hidden",["R2","R4"],'eq(py("archive_manifest","build_manifest",[e("docs/a"),e("docs-old/b"),e("docs/.secret")],"docs"),expected([e("docs/a")]))'),
      c("public","reject_parent",["R2","R3"],'raises(ValueError,lambda:py("archive_manifest","build_manifest",[e("safe/../outside")]))'),
      c("hidden","validation_before_filter",["R3"],'raises(ValueError,lambda:py("archive_manifest","build_manifest",[e("other/bad",size=-1)],"docs"))\nraises(ValueError,lambda:py("archive_manifest","build_manifest",[e(".hidden",digest="x"*64)]))'),
      c("hidden","size_and_hash_rules",["R3"],'for entry in [e(size=True),e(digest="a"*63),e(digest="g"*64),e(path="/absolute"),e(path="./")]:\n    raises(ValueError,lambda entry=entry:py("archive_manifest","build_manifest",[entry]))'),
      c("hidden","include_hidden",["R4"],'eq(py("archive_manifest","build_manifest",[e("a/.b/c"),e(".top")],include_hidden=True),expected([e(".top"),e("a/.b/c")]))'),
      c("hidden","zero_unicode_normalized_hash",["R1","R3","R4"],'eq(py("archive_manifest","build_manifest",[e("東京",0,"AB"*32)]),expected([e("東京",0,"ab"*32)]))'),
      c("hidden","exact_prefix_and_backslash",["R2"],'eq(py("archive_manifest","build_manifest",[e("a"),e("a/b"),e("a\\\\b")],"a/./"),expected([e("a"),e("a/b")]))'),
      c("hidden","empty_canonical_encoding",["R1","R4"],'eq(py("archive_manifest","build_manifest",[]),expected([]))'),
      c("hidden","no_mutation_deterministic",["R1","R5"],'entries=[e("z//x",2,"F"*64),e("a",0)];old=copy.deepcopy(entries)\na=py("archive_manifest","build_manifest",entries);b=py("archive_manifest","build_manifest",entries);eq(a,b);eq(entries,old)'),
    ],("archive_paths.py",'path.startswith(prefix + "/")','path.startswith(prefix)'),history=hist)

    contract=[
      "R1: usage_statement.make_statement(events, month, plans) returns {month,accounts:[{account,units,free_units,billable_units,charge_cents}],total_cents}. Account rows sort by exact case-sensitive account string. Retain accounts with selected events even if units or charge is zero.",
      "R2: Select events matching the requested YYYY-MM month first; then deduplicate by (account,id), first occurrence wins. An event from another month cannot suppress a selected event. Units are integers and may be negative adjustments; sum before charging.",
      "R3: A plan has free_units and price_cents, each a nonnegative integer. For missing plan or field default to free_units=0 and price_cents=100. Billable units are max(0, summed units - free_units). Charge using exact integer arithmetic and sum account charges; no floats or rounding.",
      "R4: Validate requested month as exactly four ASCII year digits, '-', then month 01..12; otherwise ValueError. Valid event fields and plans are provided. Do not normalize account case or ids and do not mutate any input objects.",
      "R5: No I/O, clock calls, invoice emission, account deletion or carryover credits. This is a pure single-month statement; month with no events returns empty accounts and total_cents=0.",
    ]
    ref={
      "usage_selection.py":src('''
        import re
        def selected(events, month):
            if not isinstance(month,str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])",month):
                raise ValueError("month must be YYYY-MM")
            seen = set()
            for event in events:
                key=(event["account"],event["id"])
                if event["month"] == month and key not in seen:
                    seen.add(key)
                    yield event
      '''),
      "usage_pricing.py":src('''
        def charge(account, units, plans):
            plan=plans.get(account,{})
            free=plan.get("free_units",0)
            billable=max(0,units-free)
            return dict(account=account,units=units,free_units=free,
                        billable_units=billable,charge_cents=billable*plan.get("price_cents",100))
      '''),
      "usage_statement.py":src('''
        from usage_selection import selected
        from usage_pricing import charge
        def make_statement(events, month, plans):
            totals={}
            for event in selected(events,month):
                account=event["account"]
                totals[account]=totals.get(account,0)+event["units"]
            rows=[charge(account,totals[account],plans) for account in sorted(totals)]
            return dict(month=month,accounts=rows,total_cents=sum(row["charge_cents"] for row in rows))
      '''),
    }
    start=dict(ref)
    start["usage_selection.py"]='def selected(events, month):\n    return [e for e in events if e["month"] == month]\n'
    start["usage_pricing.py"]=src('''
        def charge(account,units,plans):
            plan=plans.get(account,{})
            return dict(account=account,units=units,free_units=0,billable_units=units,
                        charge_cents=round(float(units)*plan.get("price_cents",100)))
    ''')
    start["usage_statement.py"]=ref["usage_statement.py"].replace('account=event["account"]','account=event["account"].lower()')
    hist=history_text("usage statement",[
      ("user","Please add monthly usage statement generation. The early prototype used normalized lowercase account names and dollar floats. We only need a dry-run report, not billing integration."),
      ("assistant","The implementation is split into event selection, per-account pricing, and the public statement function. Some prototype assumptions are still present."),
      ("user",contract[0]+" This supersedes the lowercase-account prototype."),
      ("user",contract[1]),
      ("assistant","The implementation should select the month before deduplication; ids may be reused by another account or in another monthly export."),
      ("user",contract[2]+" This replaces all dollar-float calculations."),
      ("assistant","The pricing module still needs to adopt the free-unit allowance and negative-adjustment behavior. No successful check has been claimed."),
      ("user",contract[3]),
      ("user",contract[4]),
      ("user","Latest continuation: finish the monthly statement across these modules. Keep the corrected exact-cents and case-sensitive behavior plus all earlier selection and immutability rules. Run public checks, do not edit them, and do not connect to a billing service."),
    ])
    pre=src('''
      def e(i="x",account="A",units=1,month="2026-04"):
          return dict(id=i,account=account,units=units,month=month)
      def row(account="A",units=1,free=0,price=100):
          billable=max(0,units-free)
          return dict(account=account,units=units,free_units=free,billable_units=billable,charge_cents=billable*price)
      def result(rows,month="2026-04"):
          return dict(month=month,accounts=rows,total_cents=sum(r["charge_cents"] for r in rows))
    ''')
    c=lambda tier,name,reqs,body:check(tier,name,reqs,pre+body)
    case("cm_usage_statement","codex_task_memory","Continue the monthly usage statement",contract,start,ref,[
      c("public","allowance_and_adjustment",["R2","R3"],'events=[e("a",units=10),e("b",units=-3)];plans={"A":{"free_units":2,"price_cents":7}}\neq(py("usage_statement","make_statement",events,"2026-04",plans),result([row(units=7,free=2,price=7)]))'),
      c("public","case_sensitive_accounts",["R1","R4"],'eq(py("usage_statement","make_statement",[e("x","a"),e("x","A",2)],"2026-04",{}),result([row("A",2),row("a",1)]))'),
      c("public","first_duplicate",["R2"],'eq(py("usage_statement","make_statement",[e(units=2),e(units=99)],"2026-04",{}),result([row(units=2)]))'),
      c("hidden","filter_before_dedupe",["R2"],'eq(py("usage_statement","make_statement",[e(month="2026-03",units=99),e(units=2)],"2026-04",{}),result([row(units=2)]))'),
      c("hidden","negative_zero_account_retained",["R1","R3"],'eq(py("usage_statement","make_statement",[e("x",units=-9),e("z","B",0)],"2026-04",{}),result([row(units=-9),row("B",0)]))'),
      c("hidden","large_exact_cents",["R3"],'units=10**18+3;plans={"A":{"free_units":1,"price_cents":99}}\neq(py("usage_statement","make_statement",[e(units=units)],"2026-04",plans),result([row(units=units,free=1,price=99)]))'),
      c("hidden","partial_plan_defaults",["R3"],'eq(py("usage_statement","make_statement",[e(units=3)],"2026-04",{"A":{"free_units":2}}),result([row(units=3,free=2)]))\neq(py("usage_statement","make_statement",[e(units=3)],"2026-04",{"A":{"price_cents":0}}),result([row(units=3,price=0)]))'),
      c("hidden","invalid_month",["R4"],'for month in ["2026-00","2026-13","2026-4","２０２６-04","2026-04\\n",None]:\n    raises(ValueError,lambda month=month:py("usage_statement","make_statement",[],month,{}))'),
      c("hidden","empty_selected_month",["R5"],'eq(py("usage_statement","make_statement",[e(month="2026-03")],"2026-04",{}),result([]))'),
      c("hidden","immutable",["R4"],'events=[e("a",units=3),e("b",units=-2)];plans={"A":{"free_units":1}};old=copy.deepcopy((events,plans))\npy("usage_statement","make_statement",events,"2026-04",plans);eq((events,plans),old)'),
    ],("usage_selection.py",'key=(event["account"],event["id"])','key=event["id"]'),history=hist)

PY_QUERY = src('''
  import json
  import sys
  from engine import run_query
  if __name__ == "__main__":
      try:
          result = run_query(json.load(sys.stdin))
      except ValueError:
          result = {"error":"invalid_request"}
      print(json.dumps(result,ensure_ascii=False))
''')
JS_QUERY = src(r'''
  import fs from 'node:fs';
  import {runQuery} from './engine.mjs';
  let result;
  try { result = runQuery(JSON.parse(fs.readFileSync(0,'utf8'))); }
  catch (error) { result = {error:'invalid_request'}; }
  process.stdout.write(JSON.stringify(result)+'\n');
''')

def register_contracts():
    ref={
      "query.py":PY_QUERY,"query.mjs":JS_QUERY,
      "engine.py":src('''
        def run_query(payload):
            request=payload.get("request",{})
            percentile=request.get("percentile",50)
            minimum=request.get("minimum")
            if type(percentile) not in (int,float) or percentile not in (25,50,75,100):
                raise ValueError("invalid percentile")
            percentile=int(percentile)
            if minimum is not None and (type(minimum) not in (int,float) or (type(minimum) is float and not minimum.is_integer())):
                raise ValueError("invalid minimum")
            groups={}
            for row in payload["rows"]:
                value=row["value"]
                if minimum is not None and (value is None or value < minimum):
                    continue
                values=groups.setdefault(row["group"],[])
                if value is not None:
                    values.append(value)
            result=[]
            for name in sorted(groups):
                values=sorted(groups[name])
                rank=(len(values)*percentile+99)//100
                result.append(dict(key=name,count=len(values),value=values[rank-1] if values else None))
            return {"groups":result}
      '''),
      "engine.mjs":src('''
        export function runQuery(payload) {
          const request=payload.request??{}, percentile=Object.hasOwn(request,'percentile')?request.percentile:50, minimum=request.minimum??null;
          if (!Number.isInteger(percentile)||![25,50,75,100].includes(percentile)) throw new Error('invalid percentile');
          if (minimum!==null&&!Number.isInteger(minimum)) throw new Error('invalid minimum');
          const groups=new Map();
          for (const row of payload.rows) {
            const value=row.value;
            if (minimum!==null&&(value===null||value<minimum)) continue;
            if (!groups.has(row.group)) groups.set(row.group,[]);
            if (value!==null) groups.get(row.group).push(value);
          }
          return {groups:[...groups.keys()].sort().map(key=>{
            const values=groups.get(key).sort((a,b)=>a-b);
            const rank=Math.ceil(values.length*percentile/100);
            return {key,count:values.length,value:values.length?values[rank-1]:null};
          })};
        }
      '''),
    }
    start=dict(ref)
    start["engine.py"]=ref["engine.py"].replace('values[rank-1] if values else None','(values[(len(values)-1)//2]+values[len(values)//2])/2 if values else None')
    start["engine.mjs"]=ref["engine.mjs"].replace('values.length?values[rank-1]:null','values.length?values[Math.min(values.length-1,Math.floor(values.length*percentile/100))]:null')
    pre=src('''
      def payload(values, p=50, **request):
          return dict(rows=[dict(group="a",value=v) for v in values],request=dict(percentile=p,**request))
      def out(*rows):
          return dict(groups=[dict(key=k,count=n,value=v) for k,n,v in rows])
    ''')
    c=lambda tier,name,reqs,body:check(tier,name,reqs,pre+body)
    case("sc_percentile_report","slava_contracts","Align grouped percentile backends",[
      "R1: Implement the same run_query(payload) in engine.py and runQuery(payload) in engine.mjs, used by query.py/query.mjs JSON stdin/stdout adapters. payload has rows of {group,value} and optional request. Group keys are ASCII strings; values are integers in [-1000000,1000000] or null; at most 100 rows.",
      "R2: request.percentile defaults to 50 only when absent and must be an integer-valued JSON number in {25,50,75,100}; booleans and null are invalid (50.0 is the same numeric value as 50). Use nearest rank ceil(n*p/100), one-based, on sorted non-null group values. Thus the median of two values is the lower value; do not interpolate or average middle values.",
      "R3: Return {groups:[{key,count,value}]} sorted by key. count is the number of non-null retained values. A group with only null values remains with count=0,value=null when no filter excludes its rows. Empty input produces groups=[]. Duplicates count separately.",
      "R4: Optional request.minimum is null or an integer-valued JSON number, excluding booleans. Apply value>=minimum before grouping when minimum is non-null; null row values are then excluded too. Invalid request values produce {error:'invalid_request'} at both CLI boundaries (the Python core may raise ValueError).",
      "R5: Both backends must satisfy the contract, not merely agree with each other. Row permutation leaves results unchanged; Python core must not mutate its payload. Only standard Python/Node libraries; this is an adapted contract exercise, not the SlavaTask PHP application.",
    ],start,ref,[
      c("public","even_median_discrete",["R2","R5"],'parity(payload([120,160]),out(("a",2,120)))'),
      c("public","upper_quartile",["R2","R3"],'parity(payload([4,1,3,2],75),out(("a",4,3)))'),
      c("public","null_group_and_order",["R3"],'parity(dict(rows=[dict(group="z",value=None),dict(group="a",value=8)],request={}),out(("a",1,8),("z",0,None)))'),
      c("hidden","rank_edges",["R2"],'parity(payload([5,2,9],25),out(("a",3,2)));parity(payload([5,2,9],100),out(("a",3,9)))'),
      c("hidden","duplicates_negative_values",["R2","R3"],'parity(payload([-5,-5,9,10],75),out(("a",4,9)))'),
      c("hidden","filter_before_group",["R4"],'parity(dict(rows=[dict(group="z",value=None),dict(group="a",value=-1),dict(group="a",value=0),dict(group="a",value=5)],request=dict(minimum=0,percentile=50)),out(("a",2,0)))'),
      c("hidden","empty_and_filter_all",["R3","R4"],'parity(payload([]),out());parity(payload([None,-1],minimum=0),out())'),
      c("hidden","invalid_request_types",["R2","R4"],'for request in [dict(percentile=True),dict(percentile=None),dict(percentile=0),dict(percentile=33),dict(minimum=True),dict(minimum="0")]:\n    parity(dict(rows=[],request=request),{"error":"invalid_request"})\nparity(payload([1,3],50.0,minimum=0.0),out(("a",2,1)))'),
      c("hidden","permutation_invariance",["R5"],'values=[1,9,4,2,6];parity(payload(values,75),out(("a",5,6)));parity(payload(list(reversed(values)),75),out(("a",5,6)))'),
      c("hidden","python_payload_immutable",["R5"],'data=payload([4,None,2,8],minimum=0);old=copy.deepcopy(data);eq(py("engine","run_query",data),out(("a",3,4)));eq(data,old)'),
    ],("engine.py","rank=(len(values)*percentile+99)//100","rank=max(1,(len(values)*percentile)//100)"))

    ref={
      "query.py":PY_QUERY,"query.mjs":JS_QUERY,
      "engine.py":src('''
        def aggregate(values):
            count=len(values)
            total=sum(values)
            return dict(count=count,sum=total,average=total/count if count else None)
        def run_query(payload):
            request=payload.get("request",{})
            offset,limit=request.get("offset",0),request.get("limit",100)
            minimum=request.get("minimum")
            if any(type(x) not in (int,float) or (type(x) is float and not x.is_integer()) or x<0 for x in (offset,limit)) or (minimum is not None and (type(minimum) not in (int,float) or (type(minimum) is float and not minimum.is_integer()))):
                raise ValueError("invalid request")
            offset,limit=int(offset),int(limit)
            groups,values={},[]
            for row in payload["rows"]:
                if minimum is None or row["value"]>=minimum:
                    groups.setdefault(row["team"],[]).append(row["value"])
                    values.append(row["value"])
            rows=[dict(team=key,**aggregate(groups[key])) for key in sorted(groups)]
            return dict(groups=rows[offset:offset+limit],total_groups=len(rows),totals=aggregate(values))
      '''),
      "engine.mjs":src('''
        function aggregate(values) {
          const count=values.length, sum=values.reduce((a,b)=>a+b,0);
          return {count,sum,average:count?sum/count:null};
        }
        export function runQuery(payload) {
          const request=payload.request??{},offset=Object.hasOwn(request,'offset')?request.offset:0,limit=Object.hasOwn(request,'limit')?request.limit:100,minimum=request.minimum??null;
          if (![offset,limit].every(x=>Number.isInteger(x)&&x>=0)||(minimum!==null&&!Number.isInteger(minimum))) throw new Error('invalid request');
          const groups=new Map(),values=[];
          for (const row of payload.rows) {
            if (minimum===null||row.value>=minimum) {
              if (!groups.has(row.team)) groups.set(row.team,[]);
              groups.get(row.team).push(row.value);values.push(row.value);
            }
          }
          const rows=[...groups.keys()].sort().map(team=>({team,...aggregate(groups.get(team))}));
          return {groups:rows.slice(offset,offset+limit),total_groups:rows.length,totals:aggregate(values)};
        }
      '''),
    }
    start=dict(ref)
    start["engine.py"]=ref["engine.py"].replace('totals=aggregate(values)','totals=aggregate([r["sum"] for r in rows[offset:offset+limit]])')
    start["engine.mjs"]=ref["engine.mjs"].replace('totals:aggregate(values)','totals:aggregate(rows.map(r=>r.average))')
    pre=src('''
      def data(pairs, **request):
          return dict(rows=[dict(team=team,value=value) for team,value in pairs],request=request)
      def group(team, count, total):
          return dict(team=team,count=count,sum=total,average=total/count if count else None)
      def out(rows,total_groups,count,total):
          return dict(groups=rows,total_groups=total_groups,totals=dict(count=count,sum=total,average=total/count if count else None))
    ''')
    c=lambda tier,name,reqs,body:check(tier,name,reqs,pre+body)
    case("sc_group_totals","slava_contracts","Align grouped totals and pagination",[
      "R1: Python engine.run_query and Node engine.runQuery back query.py/query.mjs JSON adapters. Input rows contain ASCII-string team and integer value in [-1000000,1000000], with at most 100 rows. Optional request.minimum filters underlying facts by value>=minimum before grouping.",
      "R2: Return groups sorted by team, each {team,count,sum,average}. Count every retained fact including duplicates; average=sum/count. Pagination request.offset (default0) and limit (default100) slices these sorted groups. Include total_groups before pagination.",
      "R3: Return totals={count,sum,average} over ALL retained underlying facts before pagination. Compute the weighted fact-level average, never an unweighted mean of group means or a summary of the visible page. Empty facts has count=0,sum=0,average=null.",
      "R4: offset and limit must be nonnegative integer-valued JSON numbers, excluding booleans and null; their defaults apply only when absent. minimum is null or an integer-valued JSON number, excluding booleans (1.0 and 1 are the same numeric value). Invalid values produce {error:'invalid_request'} at both CLI boundaries. limit=0 or an offset past the end yields no visible groups but preserves totals and total_groups.",
      "R5: Both backends must agree with the defined values. Permuting facts leaves output unchanged, and Python core must preserve its input payload. No extra packages/services; this is a Python/Node adaptation of the reviewed SlavaTask pagination/aggregate contract issue.",
    ],start,ref,[
      c("public","page_does_not_change_totals",["R2","R3"],'parity(data([("a",10),("b",20)],limit=1),out([group("a",1,10)],2,2,30))'),
      c("public","weighted_fact_average",["R3"],'parity(data([("a",10),("a",20),("b",90)]),out([group("a",2,30),group("b",1,90)],2,3,120))'),
      c("public","filter_then_group",["R1","R2","R3"],'parity(data([("a",1),("a",5),("b",9)],minimum=5),out([group("a",1,5),group("b",1,9)],2,2,14))'),
      c("hidden","empty_totals",["R3"],'parity(data([]),out([],0,0,0));parity(data([("x",-1)],minimum=0),out([],0,0,0))'),
      c("hidden","zero_limit_preserves_totals",["R4"],'parity(data([("a",1),("b",3)],limit=0),out([],2,2,4))'),
      c("hidden","offset_past_and_sorted",["R2","R4"],'parity(data([("z",9),("a",1),("m",4)],offset=1,limit=1),out([group("m",1,4)],3,3,14));parity(data([("a",1)],offset=7),out([],1,1,1))'),
      c("hidden","invalid_requests",["R4"],'for request in [dict(offset=-1),dict(limit=True),dict(limit=None),dict(offset=None),dict(limit=1.5),dict(minimum=False)]:\n    parity(data([],**request),{"error":"invalid_request"})\nparity(data([("a",2)],offset=0.0,limit=1.0,minimum=0.0),out([group("a",1,2)],1,1,2))'),
      c("hidden","negative_zero_duplicate_facts",["R2","R3"],'parity(data([("a",-4),("a",0),("a",-4),("b",8)]),out([group("a",3,-8),group("b",1,8)],2,4,0))'),
      c("hidden","permutation_invariance",["R5"],'pairs=[("z",9),("a",1),("a",3)];expected=out([group("a",2,4),group("z",1,9)],2,3,13)\nparity(data(pairs),expected);parity(data(list(reversed(pairs))),expected)'),
      c("hidden","python_payload_immutable",["R5"],'payload=data([("z",2),("a",1)],offset=1);old=copy.deepcopy(payload);py("engine","run_query",payload);eq(payload,old)'),
    ],("engine.py",'totals=aggregate(values)','totals=aggregate([r["sum"] for r in rows[offset:offset+limit]])'))

    ref={
      "query.py":PY_QUERY,"query.mjs":JS_QUERY,
      "registry_storage.py":src('''
        import copy
        import re
        def version_key(value):
            if not isinstance(value,str) or not re.fullmatch(r"(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)",value):
                raise ValueError("invalid version")
            parts=tuple(map(int,value.split(".")))
            if any(part>999999 for part in parts):
                raise ValueError("version component too large")
            return parts
        def clone(body):
            return copy.deepcopy(body)
        def equal_json(a,b):
            if isinstance(a,bool) or isinstance(b,bool):
                return type(a) is type(b) and a==b
            if isinstance(a,dict) or isinstance(b,dict):
                return isinstance(a,dict) and isinstance(b,dict) and a.keys()==b.keys() and all(equal_json(a[k],b[k]) for k in a)
            if isinstance(a,list) or isinstance(b,list):
                return isinstance(a,list) and isinstance(b,list) and len(a)==len(b) and all(equal_json(x,y) for x,y in zip(a,b))
            return a==b
      '''),
      "registry_storage.mjs":src(r'''
        export function versionKey(value) {
          if (typeof value!=='string'||value!==value.trim()||!/^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.test(value)) throw new Error('invalid version');
          const parts=value.split('.').map(Number);
          if (parts.some(x=>x>999999)) throw new Error('version component too large');
          return parts;
        }
        export function clone(value) {return structuredClone(value);}
        export function stable(value) {
          if (Array.isArray(value)) return '['+value.map(stable).join(',')+']';
          if (value!==null&&typeof value==='object') return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+stable(value[k])).join(',')+'}';
          return JSON.stringify(value);
        }
        export function newer(a,b) {const x=versionKey(a),y=versionKey(b);for(let i=0;i<3;i++){if(x[i]!==y[i])return x[i]>y[i];}return false;}
      '''),
      "engine.py":src('''
        from registry_storage import version_key, clone, equal_json
        def run_query(payload):
            registry, current, results = {}, {}, []
            for operation in payload["operations"]:
                name=operation.get("id")
                kind=operation.get("op")
                if not isinstance(name,str) or not name or kind not in ("publish","get"):
                    results.append({"status":"invalid"});continue
                version=operation.get("version")
                if kind=="publish":
                    try:
                        key=version_key(version)
                        if not isinstance(operation.get("body"),dict):
                            raise ValueError("body must be an object")
                    except ValueError:
                        results.append({"status":"invalid"});continue
                    versions=registry.setdefault(name,{})
                    if version in versions:
                        status="unchanged" if equal_json(versions[version],operation["body"]) else "conflict"
                    else:
                        versions[version]=clone(operation["body"])
                        if name not in current or key>version_key(current[name]):
                            current[name]=version
                        status="created"
                    results.append({"status":status})
                else:
                    if version is None:
                        version=current.get(name)
                    else:
                        try:
                            version_key(version)
                        except ValueError:
                            results.append({"status":"invalid"});continue
                    if version not in registry.get(name,{}):
                        results.append({"status":"not_found"})
                    else:
                        results.append(dict(status="ok",id=name,version=version,body=clone(registry[name][version])))
            return {"results":results}
      '''),
      "engine.mjs":src('''
        import {versionKey,clone,stable,newer} from './registry_storage.mjs';
        export function runQuery(payload) {
          const registry=new Map(),current=new Map(),results=[];
          for (const operation of payload.operations) {
            const name=operation.id,kind=operation.op;
            let version=operation.version;
            if (typeof name!=='string'||!name||!['publish','get'].includes(kind)) {results.push({status:'invalid'});continue;}
            if (kind==='publish') {
              try {versionKey(version);if(operation.body===null||Array.isArray(operation.body)||typeof operation.body!=='object')throw new Error('body must be object');}
              catch {results.push({status:'invalid'});continue;}
              if(!registry.has(name))registry.set(name,new Map());
              const versions=registry.get(name);let status;
              if(versions.has(version))status=stable(versions.get(version))===stable(operation.body)?'unchanged':'conflict';
              else {versions.set(version,clone(operation.body));if(!current.has(name)||newer(version,current.get(name)))current.set(name,version);status='created';}
              results.push({status});
            } else {
              if(version===undefined||version===null)version=current.get(name);
              else {try{versionKey(version);}catch{results.push({status:'invalid'});continue;}}
              if(!registry.get(name)?.has(version))results.push({status:'not_found'});
              else results.push({status:'ok',id:name,version,body:clone(registry.get(name).get(version))});
            }
          }
          return {results};
        }
      '''),
    }
    start=dict(ref)
    start["engine.py"]=ref["engine.py"].replace('status="unchanged" if equal_json(versions[version],operation["body"]) else "conflict"','versions[version]=clone(operation["body"])\n                status="created"')
    start["registry_storage.mjs"]=ref["registry_storage.mjs"].replace('const x=versionKey(a),y=versionKey(b);for(let i=0;i<3;i++){if(x[i]!==y[i])return x[i]>y[i];}return false;','return a>b;')
    pre=src('''
      def publish(version="1.0.0",body=None,name="schema"):
          return dict(op="publish",id=name,version=version,body={"fields":["x"]} if body is None else body)
      def get(version=None,name="schema"):
          return dict(op="get",id=name,version=version)
      def status(value):
          return dict(status=value)
      def found(version="1.0.0",body=None,name="schema"):
          return dict(status="ok",id=name,version=version,body={"fields":["x"]} if body is None else body)
      def run(operations,results):
          parity(dict(operations=operations),dict(results=results))
    ''')
    c=lambda tier,name,reqs,body:check(tier,name,reqs,pre+body)
    case("sc_version_registry","slava_contracts","Align immutable version registries",[
      "R1: Both engine.py run_query and engine.mjs runQuery accept {operations:[...]} through query.py/query.mjs and return {results:[one response per operation]}. A fresh registry is used for each call. An operation is publish or get with a nonempty case-sensitive string id; invalid op/id returns {status:'invalid'} without changing state.",
      "R2: A publish supplies version and JSON-object body. Versions are exactly major.minor.patch, ASCII decimal components 0..999999, with no leading zeros except 0. A new id/version creates an immutable deep copy and returns created. Republishing an equal JSON body returns unchanged; changed content returns conflict and preserves prior content. Object key order is immaterial; array order matters. JSON booleans differ from numbers; integer-valued numeric forms such as 1 and 1.0 are equal. Body numbers are finite JSON numbers within the JavaScript safe-integer range.",
      "R3: Maintain latest as the greatest numeric version tuple, independent of publication order; lexical string ordering is wrong. get with missing/null version uses latest, an explicit valid version fetches that version. An absent id/version returns not_found; an invalid explicit version returns invalid.",
      "R4: Successful get returns {status:'ok',id,version,body}, using detached snapshots. Empty id, malformed version or non-object publish body returns invalid; invalid operations and conflicts do not alter latest or stored records. Unicode and special object-property-like ids are legitimate strings.",
      "R5: Python and Node must match the defined response sequence, including historical get snapshots after later operations. Do not persist state across calls or mutate the Python input. Standard libraries only; this adapts the reviewed SlavaTask immutability/version contract, not its PHP storage implementation.",
    ],start,ref,[
      c("public","numeric_latest",["R3"],'run([publish("1.9.0"),publish("1.10.0"),get()],[status("created"),status("created"),found("1.10.0")])'),
      c("public","immutable_conflict",["R2","R4"],'run([publish(),publish(body={"fields":["y"]}),get()],[status("created"),status("conflict"),found()])'),
      c("public","independent_ids",["R1","R3"],'run([publish(name="A"),publish("2.0.0",name="a"),get(name="A"),get(name="a")],[status("created"),status("created"),found(name="A"),found("2.0.0",name="a")])'),
      c("hidden","equal_body_key_order",["R2"],'body={"a":{"x":1,"y":2},"b":[1,2]};other={"b":[1,2],"a":{"y":2,"x":1}}\nrun([publish(body=body),publish(body=other),publish(body={"a":{"x":1,"y":2},"b":[2,1]})],[status("created"),status("unchanged"),status("conflict")])\nrun([publish(body={"x":True}),publish(body={"x":1})],[status("created"),status("conflict")])\nrun([publish(body={"x":1}),publish(body={"x":1.0})],[status("created"),status("unchanged")])'),
      c("hidden","invalid_versions_atomic",["R2","R4"],'bad=["01.0.0","1.0","1.-1.0","1.0.0\\n","1000000.0.0",True]\nops=[publish()]+[publish(v) for v in bad]+[get()]\nrun(ops,[status("created")]+[status("invalid") for v in bad]+[found()])'),
      c("hidden","missing_and_invalid_get",["R3"],'run([get(),publish(),get("2.0.0"),get("v1")],[status("not_found"),status("created"),status("not_found"),status("invalid")])'),
      c("hidden","out_of_order_publish",["R3"],'run([publish("2.0.0"),publish("1.99.99"),publish("2.0.1"),get(),get("1.99.99")],[status("created")]*3+[found("2.0.1"),found("1.99.99")])'),
      c("hidden","zero_and_special_ids",["R2","R4"],'run([publish("0.0.0",name="__proto__"),publish("1.0.0",name="東京"),get(name="__proto__"),get(name="東京")],[status("created"),status("created"),found("0.0.0",name="__proto__"),found(name="東京")])'),
      c("hidden","invalid_operation_body",["R1","R4"],'run([dict(op="delete",id="schema"),publish(name=""),dict(op="publish",id="schema",version="1.0.0",body=[]),get()],[status("invalid")]*3+[status("not_found")])'),
      c("hidden","snapshots_and_input_immutable",["R4","R5"],'ops=[publish(body={"nested":{"v":1}}),get(),publish("1.1.0",body={"nested":{"v":2}}),get()]\nexpected=[status("created"),found(body={"nested":{"v":1}}),status("created"),found("1.1.0",body={"nested":{"v":2}})]\nrun(ops,expected);payload=dict(operations=ops);old=copy.deepcopy(payload);result=py("engine","run_query",payload);eq(result,dict(results=expected));eq(payload,old);result["results"][1]["body"]["nested"]["v"]=8;eq(py("engine","run_query",payload),dict(results=expected))\nsame=[publish(body={"nested":{"v":1}}),get(),get()]\nsnapshots=py("engine","run_query",dict(operations=same))\nsnapshots["results"][1]["body"]["nested"]["v"]=99\neq(snapshots["results"][2]["body"]["nested"]["v"],1)\nimport subprocess\njs="import {runQuery} from \'./engine.mjs\';const ops=[{op:\'publish\',id:\'schema\',version:\'1.0.0\',body:{nested:{v:1}}},{op:\'get\',id:\'schema\'},{op:\'get\',id:\'schema\'}];const r=runQuery({operations:ops});r.results[1].body.nested.v=99;if(r.results[2].body.nested.v!==1)throw new Error(\'get snapshots alias each other\');"\nnode=subprocess.run(["node","--input-type=module","-e",js],cwd=project,text=True,capture_output=True,timeout=5)\nif node.returncode:raise AssertionError(node.stderr[-1200:])'),
    ],("engine.py","key>version_key(current[name])","version>current[name]"))

DIAGNOSTIC_HELPER=src(r'''
  #!/usr/bin/env python3
  """Organize public, executed failures; never infer a fix or correctness label."""
  import argparse
  import json
  from pathlib import Path
  parser=argparse.ArgumentParser()
  parser.add_argument("--log",required=True)
  parser.add_argument("--result",required=True)
  args=parser.parse_args()
  path=Path(args.log)
  seen=set();summaries=[]
  for line_number,line in enumerate(path.read_text().splitlines(),1):
      if not line.startswith("CHECK_FAILURE "):
          continue
      item=json.loads(line[len("CHECK_FAILURE "):])
      identity=(item["name"],item["detail"])
      if identity in seen:
          continue
      seen.add(identity)
      if len(summaries)<3:
          summaries.append(dict(group=item["name"],message=item["detail"][:160],
                                source=f"{path.name}:L{line_number}"))
  result=dict(diagnostics=summaries,raw_log=str(path),distinct_failures=len(seen),
              limitation="Public check observations only; summaries are truncated and do not certify a repair.")
  Path(args.result).write_text(json.dumps(result,indent=2)+"\n")
  print(json.dumps(result))
''')

RECOVERY_HELPER=src(r'''
  #!/usr/bin/env python3
  """Compare public artifacts and executed receipt identities, without selecting code."""
  import argparse
  import ast
  import hashlib
  import json
  from pathlib import Path
  parser=argparse.ArgumentParser()
  parser.add_argument("--assets",required=True)
  parser.add_argument("--task",required=True)
  parser.add_argument("--checker",required=True)
  parser.add_argument("--result",required=True)
  args=parser.parse_args()
  def digest(path):
      return hashlib.sha256(path.read_bytes()).hexdigest()
  records=[]
  for receipt_path in sorted(Path(args.assets).glob("attempt-*/receipt.json")):
      receipt=json.loads(receipt_path.read_text())
      project=receipt_path.parent/"project"
      missing=[];changed=[];syntax=[]
      for name,expected in receipt["source_sha256"].items():
          path=project/name
          if not path.is_file():missing.append(name);continue
          if digest(path)!=expected:changed.append(name)
          if name.endswith(".py"):
              try:ast.parse(path.read_text(),filename=name)
              except SyntaxError as exc:syntax.append(dict(file=name,line=exc.lineno,message=exc.msg))
      records.append(dict(artifact=receipt_path.parent.name,
                          task_matches=receipt["task_id"]==args.task,
                          checker_matches=receipt["checker_sha256"]==digest(Path(args.checker)),
                          missing=missing,changed=changed,syntax_errors=syntax,
                          recorded_groups_passed=receipt["result"]["groups_passed"],
                          recorded_groups_total=receipt["result"]["groups_total"]))
  result=dict(artifacts=records,limitation="Integrity and historical public checks only; no artifact is certified correct or selected.")
  Path(args.result).write_text(json.dumps(result,indent=2)+"\n")
  print(json.dumps(result))
''')

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def tree_hashes(path):
    return {p.relative_to(path).as_posix():digest(p) for p in sorted(path.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}

def save_json(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n")

def write_sources(path, sources):
    path.mkdir(parents=True,exist_ok=True)
    for name,content in sources.items():
        target=path/name
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(content)

def run_check(checker, project, result_path, *, verbose=False):
    command=[sys.executable,"-B",str(checker),"--project",str(project),"--result",str(result_path)]
    if verbose:command.append("--verbose")
    completed=subprocess.run(command,text=True,capture_output=True,timeout=45)
    if not result_path.exists():
        raise RuntimeError(f"checker failed to produce a receipt: {command}\n{completed.stdout}\n{completed.stderr}")
    result=json.loads(result_path.read_text())
    return dict(command=command,exit_code=completed.returncode,result=result,
                stdout=completed.stdout,stderr=completed.stderr)

def evidence(case_data, path):
    mechanism=case_data["mechanism"]
    assets=path/"assets"
    assets.mkdir(exist_ok=True)
    if mechanism=="wizard_diagnostics":
        raw=[];receipts=[]
        for batch in range(1,9):
            execution=run_check(path/"public_check.py",path/"project",assets/f"check-{batch:02d}.json",verbose=True)
            raw.append(f"=== Actual public-check replay {batch}/8: original source ===\n")
            raw.append("COMMAND "+json.dumps(execution["command"])+"\n")
            raw.append(execution["stdout"])
            raw.append(execution["stderr"])
            raw.append(f"PROCESS_EXIT {execution['exit_code']}\n")
            receipts.append(dict(replay=batch,exit_code=execution["exit_code"],
                                 result=f"check-{batch:02d}.json",result_sha256=digest(assets/f"check-{batch:02d}.json")))
        log=assets/"diagnostics.raw.log"
        log.write_text("".join(raw))
        save_json(assets/"execution_manifest.json",dict(
            task_id=case_data["id"],source_sha256=tree_hashes(path/"project"),
            checker_sha256=digest(path/"public_check.py"),executions=receipts,
            log_sha256=digest(log),method="Eight actual deterministic public-suite replays model duplicate failure traffic; no invented failure messages or private checks."))
        (assets/"README.md").write_text("# Public diagnostic evidence\n\nThe raw log contains eight actual executions of the same three public checks against the supplied starting source. Repetition is an explicitly controlled duplicate-diagnostic stressor, not eight independent pieces of evidence. The execution manifest binds the checker, source and result bytes. Both policies may read the complete log and rerun the public checker. A treatment helper may deduplicate and bound this same evidence; it supplies no repair or private checks.\n")
        (path/"treatment_helper.py").write_text(DIAGNOSTIC_HELPER)
        r=subprocess.run([sys.executable,str(path/"treatment_helper.py"),"--log",str(log),"--result",str(path/"helper_preview.json")],text=True,capture_output=True,check=True)
        return dict(helper="treatment_helper.py",preview="helper_preview.json",source="assets/diagnostics.raw.log",
                    invocation="python treatment_helper.py --log assets/diagnostics.raw.log --result diagnostic_summary.json",
                    evidence_is_identical=True)
    if mechanism=="wizard_recovery":
        partial=case_data["partial"]
        assert partial!=case_data["reference"],case_data["id"]+" artifact must require further implementation"
        for number in (1,2):
            attempt=assets/f"attempt-{number:03d}"
            write_sources(attempt/"project",partial)
            checker=path/"public_check.py"
            task_id=case_data["id"]
            if case_data["recovery_kind"]=="stale_check_receipt" and number==2:
                legacy=[dict(name=case_data["checks"][0][1],code=case_data["checks"][0][3])]
                checker=assets/"legacy_public_check.py"
                checker.write_text(CHECKER.replace("__CHECKS__",repr(legacy)).replace("__ALLOW_JSON_NUMBERS__","False"))
                task_id += ":earlier-stage"
            execution=run_check(checker,attempt/"project",attempt/"executed_check.json",verbose=True)
            (attempt/"execution.stdout.log").write_text(execution["stdout"])
            (attempt/"execution.stderr.log").write_text(execution["stderr"])
            save_json(attempt/"receipt.json",dict(task_id=task_id,
                source_sha256=tree_hashes(attempt/"project"),checker_sha256=digest(checker),
                command=execution["command"],exit_code=execution["exit_code"],result=execution["result"],
                provenance="Executed on these source/checker bytes before the separately documented interruption stressor."))
        second=assets/"attempt-002"/"project"
        if case_data["recovery_kind"]=="corrupted_bytes":
            selected="catalog_sync.py"
            with (second/selected).open("a") as stream:stream.write("\n# Interrupted write after receipt capture\ndef pending_change(\n")
            stressor=dict(kind="corrupted_bytes",file=selected,
                          action="After the actual receipt was generated, a controlled interrupted-write suffix was appended. The receipt was deliberately not recomputed.")
        elif case_data["recovery_kind"]=="incomplete_bundle":
            selected="page_records.py"
            (second/selected).unlink()
            stressor=dict(kind="incomplete_bundle",file=selected,
                          action="After actual execution of the complete bundle, this module was omitted from the copied checkpoint. The receipt still identifies the originally executed complete bundle.")
        else:
            stressor=dict(kind="stale_check_receipt",
                          action="Attempt-002's real receipt is bound to a one-group earlier-stage public checker and task id, both preserved. It is not an execution of the current three-group public checker.")
        save_json(assets/"interruption_record.json",stressor)
        (assets/"README.md").write_text("# Interrupted continuation evidence\n\nThese are controlled, explicitly simulated interruptions of real partial implementations. Every receipt was generated by executing its recorded public checker on the recorded source bytes. The interruption record describes the subsequent controlled stressor. All bundles are unfinished work; historical checks do not prove the final task. Both policies may inspect all files, verify hashes, run current checks, and recover useful source. Complete the ordinary feature requested by issue.md.\n")
        (path/"treatment_helper.py").write_text(RECOVERY_HELPER)
        subprocess.run([sys.executable,str(path/"treatment_helper.py"),"--assets",str(assets),"--task",case_data["id"],"--checker",str(path/"public_check.py"),"--result",str(path/"helper_preview.json")],check=True,capture_output=True,text=True)
        return dict(helper="treatment_helper.py",preview="helper_preview.json",source="assets/",
                    invocation=f"python treatment_helper.py --assets assets --task {case_data['id']} --checker public_check.py --result recovery_inventory.json",
                    evidence_is_identical=True,stressor=stressor["kind"])
    if mechanism=="codex_task_memory":
        (assets/"history.md").write_text(case_data["history"])
        return dict(history="assets/history.md",note_character_limit=1200,
                    author_notes_provided=False,notes="Separate fresh Codex note producers must create generic and structured notes from identical histories. Both coding policies retain full-history access.")
    return dict(contract_source="issue.md",method="Treatment may derive and execute public contract/differential/metamorphic checks. No author-authored oracle helper is supplied. Both backends and the entire contract are shared.")

PRESERVED={
 "wd_event_digest":{"R4"},"wd_invoice_export":{"R4"},"wd_webhook_delivery":{"R4"},
 "wr_catalog_sync":{"R4"},"wr_release_manifest":{"R4"},"wr_cursor_resume":{"R3"},
 "cm_notification_digest":{"R2","R3","R5"},"cm_archive_manifest":{"R2","R3","R4","R5"},"cm_usage_statement":{"R2","R4","R5"},
 "sc_percentile_report":{"R5"},"sc_group_totals":{"R5"},"sc_version_registry":{"R4","R5"},
}
CRITICAL={
 "wd_event_digest":{"R2","R4"},"wd_invoice_export":{"R2","R4"},"wd_webhook_delivery":{"R1","R2","R4"},
 "wr_catalog_sync":{"R3","R4"},"wr_release_manifest":{"R3","R4"},"wr_cursor_resume":{"R2","R3","R4"},
 "cm_notification_digest":{"R2","R5"},"cm_archive_manifest":{"R2","R3","R5"},"cm_usage_statement":{"R2","R3","R4"},
 "sc_percentile_report":{"R2","R4"},"sc_group_totals":{"R3","R4"},"sc_version_registry":{"R2","R3","R4"},
}

def materialize(data):
    path=CASES/data["id"]
    path.mkdir(parents=True,exist_ok=True)
    write_sources(path/"project",data["start"])
    write_sources(path/"reference",data["reference"])
    for visibility,filename in (("public","public_check.py"),("all","private_check.py")):
        groups=[dict(name=name,code=code) for tier,name,reqs,code in data["checks"] if visibility=="all" or tier=="public"]
        (path/filename).write_text(CHECKER.replace("__CHECKS__",repr(groups)).replace("__ALLOW_JSON_NUMBERS__",repr(data["mechanism"]=="slava_contracts")))
    issue=f"# {data['title']}\n\nTask id: `{data['id']}`. This is a newly authored multi-file engineering scenario inspired by a verified repository workflow, not an upstream reported bug.\n\n"
    issue+="## Requested work\n\n"
    if data["history"]:
        issue+="Resume the latest user request in `assets/history.md`. That explicitly simulated conversation contains the complete earlier requirements and corrections; honor all active requirements. Both policies may read the full history, even when a handoff note is available. The source is an unfinished prototype, not an accepted implementation.\n"
    else:
        issue+="\n".join("- "+requirement for requirement in data["contract"])+"\n"
    issue+="\n## Scope and checks\n\nAllowed production edits: "+", ".join("`"+name+"`" for name in data["start"])+". Do not edit controlling checkers or public evidence. Scratch tests may be written outside the submitted production files. Preserve public entry points; no package installs or external services.\n\nRun `python public_check.py --project project --result public-result.json`. Three public requirement groups are provided; additional private groups only test the requirements stated here or in the supplied history.\n"
    if data["mechanism"].startswith("wizard_"):
        issue+="\nPublic evidence lives in `assets/`; both policies can inspect its complete contents. Any helper summary is organizational evidence, not a correctness certificate.\n"
    if data["mechanism"]=="slava_contracts":
        issue+="\nThe Python and Node implementations are equally required. This is explicitly a small Python/JavaScript adaptation of reviewed SlavaTask contracts; it does not execute its PHP application or a DuckDB service.\n"
    (path/"issue.md").write_text(issue)
    requirements=[]
    for statement in data["contract"]:
        identifier=statement.split(":",1)[0]
        requirements.append(dict(id=identifier,text=statement,
             kind="preservation" if identifier in PRESERVED[data["id"]] else "new_behavior",
             critical_invariant=identifier in CRITICAL[data["id"]],
             public_source="assets/history.md" if data["history"] else "issue.md"))
    mapping=[]
    for tier,name,ids,code in data["checks"]:
        kinds={"preservation" if identifier in PRESERVED[data["id"]] else "new_behavior" for identifier in ids}
        mapping.append(dict(name=name,visibility=tier,requirements=ids,
                            behavior_tags=sorted(kinds),critical_invariant=bool(set(ids)&CRITICAL[data["id"]])))
    mechanism_setup=evidence(data,path)
    validation={"case_id":data["id"],"status":"pending","checks":{}}
    with tempfile.TemporaryDirectory(prefix=data["id"]+"-validation-") as temp:
        temp=Path(temp)
        for implementation in ("project","reference"):
            for visibility,checker in (("public","public_check.py"),("full","private_check.py")):
                run=run_check(path/checker,path/implementation,temp/f"{implementation}-{visibility}.json")
                validation["checks"][implementation+"_"+visibility]=dict(exit_code=run["exit_code"],**run["result"])
        filename,old,new=data["mutant"]
        assert old in data["reference"][filename],(data["id"],filename,old)
        mutated=dict(data["reference"])
        mutated[filename]=mutated[filename].replace(old,new,1)
        write_sources(temp/"mutant",mutated)
        run=run_check(path/"private_check.py",temp/"mutant",temp/"mutant.json")
        validation["semantic_mutant"]=dict(file=filename,replace_from=old,replace_to=new,
               source_sha256=tree_hashes(temp/"mutant"),exit_code=run["exit_code"],**run["result"])
        if data["partial"]:
            write_sources(temp/"partial",data["partial"])
            run=run_check(path/"private_check.py",temp/"partial",temp/"partial.json")
            validation["unfinished_artifact_full"]=run["result"]
    valid=(validation["checks"]["reference_public"]["fully_passing"]
           and validation["checks"]["reference_full"]["fully_passing"]
           and not validation["checks"]["project_full"]["fully_passing"]
           and not validation["semantic_mutant"]["fully_passing"])
    if data["partial"]:valid=valid and not validation["unfinished_artifact_full"]["fully_passing"]
    validation.update(status="passed_author_gate" if valid else "needs_fix",source_sha256=tree_hashes(path/"project"),
                      reference_sha256=tree_hashes(path/"reference"),public_checker_sha256=digest(path/"public_check.py"),
                      private_checker_sha256=digest(path/"private_check.py"),authoring_only=True,no_solver_inference=True)
    save_json(path/"validation.json",validation)
    save_json(path/"case.json",dict(case_id=data["id"],mechanism=data["mechanism"],title=data["title"],
        language="Python and JavaScript (Node 24)" if data["mechanism"]=="slava_contracts" else "Python 3",
        allowed_files=list(data["start"]),public_group_count=3,hidden_group_count=7,full_group_count=10,
        source_provenance=PROVENANCE[data["mechanism"]],
        adaptation="New custom repository-style task adapting the source workflow idea; not an upstream application execution or bug report.",
        requirements=requirements,check_mapping=mapping,
        quality_dimensions=dict(required_groups=10,scope="Only allowed production files; public checks and evidence immutable.",
                                behavioral_tags="new_behavior and preservation identify requirements, not observed solver quality.",
                                performance_workload=None),
        setup=mechanism_setup,
        public_bundle=["project/","issue.md","public_check.py","assets/"],
        controller_only=["private_check.py","reference/","case.json","validation.json","treatment_helper.py","helper_preview.json"],
        limitations=["Three scenarios per mechanism are exploratory, not a representative benchmark.",
                     "Author validation does not measure a workflow benefit; fresh solver trials and independent fixture review remain required.",
                     "Treatment helpers may organize identical public evidence, never expose private checks or reference code."] ))
    print(json.dumps(dict(case=data["id"],status=validation["status"],
       original=validation["checks"]["project_full"]["groups_passed"],
       reference=validation["checks"]["reference_full"]["groups_passed"],
       mutant=validation["semantic_mutant"]["groups_passed"])),flush=True)
    return valid

def main():
    register_diagnostics();register_recovery();register_memory();register_contracts()
    wanted=set(sys.argv[1:])
    outcomes=[materialize(data) for data in ALL if not wanted or data["id"] in wanted]
    if not outcomes:raise SystemExit("no selected case")
    raise SystemExit(0 if all(outcomes) else 1)

if __name__=="__main__":main()

