"""JSONL adapter for local queue runners and support replay sessions."""
import argparse
import json
import sys

from .engine import Engine
from .errors import WorkflowError
from .snapshots import read_file, write_file


def dispatch(engine, request):
    action = request.get("action")
    if action == "submit":
        return engine.submit(request["workflow"], request["jobs"], request.get("now", 0))
    if action == "claim":
        return engine.claim(request["worker"], request["now"], request.get("limit", 1))
    if action == "complete":
        return engine.complete(request["token"], request.get("result"), request["now"])
    if action == "fail":
        return engine.fail(request["token"], request.get("error"), request["now"])
    if action == "cancel":
        return engine.cancel(request["workflow"], request["job"], request["now"])
    if action == "events":
        return engine.events(request.get("since", 0), request.get("limit", 100))
    if action == "list":
        return engine.list_jobs(request.get("workflow"), request.get("status"))
    if action == "apply":
        return engine.apply(request["commands"], request["now"])
    if action == "report":
        return engine.workflow_report(request["workflow"])
    if action == "history":
        return engine.outcome_history(request["workflow"], request["job"])
    if action == "summary":
        return engine.summary()
    if action == "snapshot":
        return engine.snapshot()
    raise WorkflowError("INVALID", "unknown action")


def run_lines(engine, source, destination):
    failures = 0
    for line_number, line in enumerate(source, 1):
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            result = {"ok": True, "result": dispatch(engine, request)}
        except WorkflowError as exc:
            failures += 1
            result = {"ok": False, "error": exc.as_dict()}
        except (ValueError, TypeError, KeyError):
            failures += 1
            result = {"ok": False, "error": {"code": "INVALID", "message": "malformed request"}}
        result["line"] = line_number
        destination.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
        destination.flush()
    return failures


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run local workflow commands")
    parser.add_argument("--state", help="load and atomically replace this JSON state file")
    parser.add_argument("--cpu", type=int, default=2)
    parser.add_argument("--gpu", type=int, default=1)
    args = parser.parse_args(argv)
    engine = Engine(capacity={"cpu": args.cpu, "gpu": args.gpu})
    if args.state:
        from pathlib import Path
        if Path(args.state).exists():
            engine = Engine(snapshot=read_file(args.state))
    failures = run_lines(engine, sys.stdin, sys.stdout)
    if args.state:
        write_file(args.state, engine.snapshot())
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
