"""Line-oriented local adapter. It never opens a network connection."""
import argparse
import json
import sys

from .errors import SyncError
from .service import SyncService
from .snapshots import read_file, write_file


def dispatch(service, request):
    action = request.get("action")
    if action == "commit":
        return service.commit(request["batch"])
    if action == "enqueue":
        return service.enqueue(request["batch"])
    if action == "pull":
        return service.pull(request["tenant"], request.get("since", 0), request.get("limit", 100))
    if action == "list":
        return service.list_records(request["tenant"], request.get("include_deleted", False))
    if action == "pending":
        return service.pending(request["tenant"], request.get("client"))
    if action == "snapshot":
        return service.snapshot()
    raise SyncError("INVALID", "unknown action")


def run_lines(service, source, destination):
    failures = 0
    for line_number, line in enumerate(source, 1):
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            result = {"ok": True, "result": dispatch(service, request)}
        except SyncError as exc:
            failures += 1
            result = {"ok": False, "error": exc.as_dict()}
        except (KeyError, TypeError, ValueError):
            failures += 1
            result = {"ok": False, "error": {"code": "INVALID", "message": "malformed request"}}
        result["line"] = line_number
        destination.write(json.dumps(result, sort_keys=True, ensure_ascii=False) + "\n")
        destination.flush()
    return failures


def main(argv=None):
    parser = argparse.ArgumentParser(description="Replay local field-sync commands")
    parser.add_argument("--state", help="load and atomically update this JSON state file")
    args = parser.parse_args(argv)
    service = SyncService()
    if args.state:
        from pathlib import Path
        if Path(args.state).exists():
            service = SyncService(read_file(args.state))
    failures = run_lines(service, sys.stdin, sys.stdout)
    if args.state:
        write_file(args.state, service.snapshot())
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
