"""Controller-only authoring source for a staged durable scheduler fixture."""
from pathlib import Path
import copy
import json
import textwrap

BASE = Path(__file__).resolve().parents[1] / "lease_workflows"
MODULES = {}


def module(name, text):
    MODULES[name] = textwrap.dedent(text).lstrip()


module("__init__.py", '''
"""Small durable workflow engine with an explicit logical clock."""
from .engine import Engine
from .errors import WorkflowError

__all__ = ["Engine", "WorkflowError"]
''')

module("errors.py", '''
"""Stable error codes are part of the local worker protocol."""
import copy


class WorkflowError(ValueError):
    def __init__(self, code, message, details=None):
        self.code = code
        self.details = copy.deepcopy(details or {})
        super().__init__(message)

    def as_dict(self):
        return {"code": self.code, "message": str(self), "details": self.details}


def require(condition, code, message, details=None):
    if not condition:
        raise WorkflowError(code, message, details)
''')

module("codec.py", '''
"""Validate external jobs and make tokens unambiguous across identifiers."""
import base64
import copy
import json
import math

from .errors import WorkflowError, require


def clone(value):
    return copy.deepcopy(value)


def text(value, name):
    require(isinstance(value, str) and bool(value) and len(value) <= 120,
            "INVALID", name + " must be nonempty text of at most 120 characters")
    return value


def integer(value, name, minimum=0):
    require(type(value) is int and value >= minimum, "INVALID", name + " must be an integer")
    return value


def json_value(value):
    if value is None or type(value) in {str, bool, int}:
        return clone(value)
    if type(value) is float:
        require(math.isfinite(value), "INVALID", "nonfinite JSON number")
        return value
    if isinstance(value, list):
        return [json_value(item) for item in value]
    require(isinstance(value, dict) and all(isinstance(key, str) for key in value),
            "INVALID", "value must be JSON")
    return {key: json_value(item) for key, item in value.items()}


def resources(value, name="resources", allow_zero=False):
    require(isinstance(value, dict), "INVALID", name + " must be an object")
    for key, amount in value.items():
        text(key, "resource name")
        integer(amount, key, 0 if allow_zero else 1)
    return clone(value)


def job_spec(value):
    require(isinstance(value, dict), "INVALID", "job must be an object")
    allowed = {"id", "depends", "resources", "priority", "max_attempts", "retry_delay", "payload"}
    require("id" in value and set(value) <= allowed, "INVALID", "invalid job shape")
    key = text(value["id"], "job id")
    depends = value.get("depends", [])
    require(isinstance(depends, list), "INVALID", "depends must be a list")
    for dependency in depends:
        text(dependency, "dependency")
    require(len(depends) == len(set(depends)), "INVALID", "duplicate dependency")
    require(type(value.get("priority", 0)) is int, "INVALID", "priority must be an integer")
    return {"id": key, "depends": list(depends),
            "resources": resources(value.get("resources", {"cpu": 1})),
            "priority": value.get("priority", 0),
            "max_attempts": integer(value.get("max_attempts", 1), "max_attempts", 1),
            "retry_delay": integer(value.get("retry_delay", 0), "retry_delay"),
            "payload": json_value(value.get("payload"))}


def encode_token(workflow, job, attempt, serial):
    value = json.dumps([workflow, job, attempt, serial], ensure_ascii=False,
                       separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def decode_token(token):
    require(isinstance(token, str) and bool(token), "TOKEN", "invalid token")
    try:
        raw = base64.b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True)
        value = json.loads(raw.decode("utf-8"))
        valid = isinstance(value, list) and len(value) == 4 and all(isinstance(x, str) for x in value[:2])
        valid = valid and all(type(x) is int and x >= 1 for x in value[2:])
        require(valid, "TOKEN", "invalid token content")
        require(encode_token(*value) == token, "TOKEN", "noncanonical token")
        return value
    except (ValueError, UnicodeError, TypeError) as exc:
        if isinstance(exc, WorkflowError):
            raise
        raise WorkflowError("TOKEN", "invalid token encoding") from exc
''')

module("graph.py", '''
"""Stable graph order is shared by submission and cascading operations."""
from .errors import require


def topological(specifications):
    by_id = {job["id"]: job for job in specifications}
    require(len(by_id) == len(specifications), "DUPLICATE", "duplicate job id")
    order = {job["id"]: index for index, job in enumerate(specifications)}
    incoming = {}
    successors = {key: [] for key in by_id}
    for job in specifications:
        incoming[job["id"]] = len(job["depends"])
        for dependency in job["depends"]:
            require(dependency in by_id, "DEPENDENCY", "dependency is outside workflow")
            successors[dependency].append(job["id"])
    ready = sorted((key for key in by_id if incoming[key] == 0), key=order.get)
    result = []
    while ready:
        key = ready.pop(0)
        result.append(key)
        for successor in successors[key]:
            incoming[successor] -= 1
            if incoming[successor] == 0:
                ready.append(successor)
        ready.sort(key=order.get)
    require(len(result) == len(by_id), "CYCLE", "workflow contains a dependency cycle")
    return result


def descendants(jobs, root):
    require(root in jobs, "NOT_FOUND", "job does not exist")
    selected = {root}
    changed = True
    while changed:
        changed = False
        for key, job in jobs.items():
            if key not in selected and selected.intersection(job["depends"]):
                selected.add(key)
                changed = True
    specs = sorted(jobs.values(), key=lambda job: job["order"])
    return [key for key in topological(specs) if key in selected]


def dependencies_succeeded(workflow, job):
    return all(workflow["jobs"][key]["status"] == "succeeded" for key in job["depends"])


def blocked_by(workflow, job):
    return [key for key in job["depends"] if workflow["jobs"][key]["status"] != "succeeded"]
''')

module("model.py", '''
"""Durable state and stable public projections."""
from .codec import clone, integer
from .errors import require


STATUSES = {"pending", "running", "succeeded", "failed", "cancelled"}


def empty_state(capacity):
    return {"schema": 2, "capacity": clone(capacity), "clock": 0,
            "next_order": 0, "next_token": 1, "workflows": {}, "outcomes": {}, "events": []}


def all_jobs(state):
    for workflow in state["workflows"].values():
        yield from workflow["jobs"].values()


def locate(state, workflow, job):
    require(workflow in state["workflows"] and job in state["workflows"][workflow]["jobs"],
            "NOT_FOUND", "job does not exist")
    return state["workflows"][workflow]["jobs"][job]


def check_time(state, now):
    integer(now, "now")
    require(now >= state["clock"], "CLOCK", "logical time cannot move backwards")


def job_view(job):
    return clone({key: value for key, value in job.items() if key != "order"})


def lease_view(job):
    active = job["active"]
    result = {"token": active["token"], "workflow": job["workflow"], "job": job["id"],
              "attempt": job["attempts"], "worker": active["worker"], "payload": clone(job["payload"])}
    if "expires_at" in active:
        result["expires_at"] = active["expires_at"]
    return result


def validate_state(state):
    required = {"schema", "capacity", "clock", "next_order", "next_token", "workflows", "outcomes", "events"}
    require(isinstance(state, dict) and set(state) == required, "SNAPSHOT", "invalid snapshot shape")
    require(state["schema"] == 2, "SNAPSHOT", "unsupported snapshot schema")
    require(type(state["clock"]) is int and state["clock"] >= 0, "SNAPSHOT", "invalid clock")
    require(type(state["next_token"]) is int and state["next_token"] >= 1,
            "SNAPSHOT", "invalid token allocator")
    orders = []
    for workflow_id, workflow in state["workflows"].items():
        for key, job in workflow["jobs"].items():
            require(job["workflow"] == workflow_id and job["id"] == key, "SNAPSHOT", "job identity mismatch")
            require(job["status"] in STATUSES, "SNAPSHOT", "invalid job state")
            require((job["active"] is not None) == (job["status"] == "running"),
                    "SNAPSHOT", "running state and token disagree")
            require(type(job["attempts"]) is int and 0 <= job["attempts"] <= job["max_attempts"],
                    "SNAPSHOT", "invalid attempt count")
            orders.append(job["order"])
    require(len(orders) == len(set(orders)) and all(order < state["next_order"] for order in orders),
            "SNAPSHOT", "invalid submission order")
    for index, event in enumerate(state["events"], 1):
        require(event["sequence"] == index and event["at"] <= state["clock"],
                "SNAPSHOT", "invalid audit event order")
    return clone(state)
''')

module("resources.py", '''
"""Resource accounting is derived from active jobs, never a cached balance."""
from .codec import clone
from .errors import require
from .model import all_jobs


def usage(state):
    result = {key: 0 for key in state["capacity"]}
    for job in all_jobs(state):
        if job["status"] == "running":
            for resource, amount in job["resources"].items():
                result[resource] = result.get(resource, 0) + amount
    return result


def fits(capacity, used, required):
    return all(used.get(key, 0) + amount <= capacity.get(key, 0)
               for key, amount in required.items())


def reserve(used, required):
    for key, amount in required.items():
        used[key] = used.get(key, 0) + amount


def available(state):
    used = usage(state)
    return {key: capacity - used.get(key, 0) for key, capacity in state["capacity"].items()}


def validate_request(capacity, required):
    for key, amount in required.items():
        require(key in capacity and amount <= capacity[key], "CAPACITY",
                "job requests more resources than the engine owns", {"resource": key})


def validate_usage(state):
    used = usage(state)
    require(all(value <= state["capacity"].get(key, 0) for key, value in used.items()),
            "SNAPSHOT", "snapshot overcommits resources")
    return clone(used)
''')

module("audit.py", '''
"""Append-only audit events and strictly bounded pagination."""
from .codec import clone, integer
from .errors import require


def append(state, job, kind, now, details=None):
    event = {"sequence": len(state["events"]) + 1, "at": now,
             "workflow": job["workflow"], "job": job["id"],
             "type": kind, "attempt": job["attempts"], "details": clone(details or {})}
    state["events"].append(event)
    return clone(event)


def page(state, since=0, limit=100):
    integer(since, "since")
    integer(limit, "limit", 1)
    require(limit <= 1000, "INVALID", "event page exceeds 1000")
    require(since <= len(state["events"]), "CURSOR", "event cursor is ahead")
    remaining = state["events"][since:]
    events = remaining[:limit]
    return {"events": clone(events), "cursor": events[-1]["sequence"] if events else since,
            "has_more": len(events) < len(remaining)}


def counts(state):
    result = {}
    for event in state["events"]:
        key = event["type"]
        result[key] = result.get(key, 0) + 1
    return dict(sorted(result.items()))
''')

module("receipts.py", '''
"""Completed tokens retain their original receipts across later attempts."""
from .codec import clone, decode_token
from .errors import require
from .model import job_view, locate


def replay(state, token, kind, value):
    decode_token(token)
    prior = state["outcomes"].get(token)
    if prior is None:
        return None
    require(prior["kind"] != "stale", "STALE_TOKEN", "lease was invalidated")
    require(prior["kind"] == kind and prior["value"] == value, "OUTCOME_MISMATCH",
            "token already has another outcome")
    return clone(prior["receipt"])


def active_job(state, token):
    workflow, key, attempt, serial = decode_token(token)
    require(token not in state["outcomes"], "STALE_TOKEN", "token is no longer active")
    job = locate(state, workflow, key)
    require(job["active"] is not None and job["active"]["token"] == token and
            job["attempts"] == attempt, "TOKEN", "token does not own this attempt")
    return job


def save(state, token, kind, value, job):
    receipt = job_view(job)
    state["outcomes"][token] = {"kind": kind, "value": clone(value), "receipt": clone(receipt)}
    return receipt


def invalidate(state, token, reason, job):
    return save(state, token, "stale", {"reason": reason}, job)
''')

module("transitions.py", '''
"""Pure staged-state transitions; Engine publishes only a successful stage."""
from . import audit, receipts, resources
from .codec import clone, encode_token, integer, job_spec, text
from .errors import require
from .graph import dependencies_succeeded, descendants, topological
from .model import all_jobs, job_view, lease_view, locate


def submit(state, workflow, values, now):
    text(workflow, "workflow")
    require(workflow not in state["workflows"], "DUPLICATE", "workflow already exists")
    require(isinstance(values, list) and bool(values), "INVALID", "jobs must be a nonempty list")
    specifications = [job_spec(value) for value in values]
    topological(specifications)
    for specification in specifications:
        resources.validate_request(state["capacity"], specification["resources"])
    jobs = {}
    for specification in specifications:
        job = clone(specification)
        job.update({"workflow": workflow, "order": state["next_order"],
                    "status": "pending", "attempts": 0, "available_at": now,
                    "active": None, "result": None, "last_error": None})
        state["next_order"] += 1
        jobs[job["id"]] = job
        audit.append(state, job, "submitted", now)
    state["workflows"][workflow] = {"jobs": jobs}
    return {"workflow": workflow, "jobs": list(jobs)}


def claim(state, worker, now, limit, lease_for=30):
    text(worker, "worker")
    integer(limit, "limit", 1)
    require(limit <= 100, "INVALID", "claim limit exceeds 100")
    integer(lease_for, "lease_for", 1)
    ready = [job for job in all_jobs(state) if job["status"] == "pending" and
             job["available_at"] <= now and dependencies_succeeded(state["workflows"][job["workflow"]], job)]
    ready.sort(key=lambda job: (-job["priority"], job["order"], job["id"]))
    used = resources.usage(state)
    claimed = []
    for job in ready:
        if len(claimed) >= limit:
            break
        if not resources.fits(state["capacity"], used, job["resources"]):
            continue
        job["attempts"] += 1
        token = encode_token(job["workflow"], job["id"], job["attempts"], state["next_token"])
        state["next_token"] += 1
        job["status"] = "running"
        job["active"] = {"token": token, "worker": worker, "claimed_at": now, "expires_at": now + lease_for}
        resources.reserve(used, job["resources"])
        audit.append(state, job, "claimed", now, {"worker": worker, "token": token})
        claimed.append(lease_view(job))
    return claimed


def settle(state, token, kind, value, now):
    job = receipts.active_job(state, token)
    deadline = job["active"].get("expires_at")
    require(deadline is None or now < deadline, "EXPIRED", "lease deadline has passed")
    job["active"] = None
    if kind == "complete":
        job["status"] = "succeeded"
        job["result"] = clone(value)
        job["last_error"] = None
        audit.append(state, job, "succeeded", now)
    else:
        job["last_error"] = clone(value)
        if job["attempts"] < job["max_attempts"]:
            job["status"] = "pending"
            job["available_at"] = now + job["retry_delay"] * job["attempts"]
            audit.append(state, job, "retry_scheduled", now, {"available_at": job["available_at"]})
        else:
            job["status"] = "failed"
            audit.append(state, job, "failed", now)
    return receipts.save(state, token, kind, value, job)


def cancel(state, workflow, key, now, cascade=False):
    require(type(cascade) is bool, "INVALID", "cascade must be a boolean")
    job = locate(state, workflow, key)
    if not cascade:
        if job["status"] == "cancelled":
            return job_view(job)
        require(job["status"] != "running", "RUNNING", "use cascading cancellation to fence a worker")
        require(job["status"] == "pending", "TERMINAL", "job already reached a terminal state")
        job["status"] = "cancelled"
        audit.append(state, job, "cancelled", now)
        return job_view(job)
    selected = descendants(state["workflows"][workflow]["jobs"], key)
    changed = []
    for key in selected:
        job = locate(state, workflow, key)
        if job["status"] in {"succeeded", "failed", "cancelled"}:
            continue
        token = job["active"]["token"] if job["active"] else None
        job["active"] = None
        job["status"] = "cancelled"
        if token is not None:
            receipts.invalidate(state, token, "cancelled", job)
        audit.append(state, job, "cancelled", now, {"cascade": True})
        changed.append(job["id"])
    return {"workflow": workflow, "cancelled": changed}


def renew(state, token, worker, now, extend_by):
    text(worker, "worker")
    integer(extend_by, "extend_by", 1)
    job = receipts.active_job(state, token)
    active = job["active"]
    require(active["worker"] == worker, "OWNER", "worker does not own this lease")
    deadline = active.get("expires_at")
    require(deadline is not None, "LEGACY_LEASE", "legacy running attempts have no renewable deadline")
    require(now < deadline, "EXPIRED", "lease deadline has passed")
    new_deadline = max(deadline, now + extend_by)
    if new_deadline != deadline:
        active["expires_at"] = new_deadline
        audit.append(state, job, "renewed", now, {"expires_at": new_deadline})
    return lease_view(job)


def reconcile(state, now):
    expired = [job for job in all_jobs(state) if job["status"] == "running" and
               job["active"].get("expires_at") is not None and job["active"]["expires_at"] <= now]
    expired.sort(key=lambda job: (job["active"]["expires_at"], job["order"], job["id"]))
    result = []
    for job in expired:
        deadline = job["active"]["expires_at"]
        token = job["active"]["token"]
        job["active"] = None
        job["last_error"] = {"code": "LEASE_EXPIRED"}
        if job["attempts"] < job["max_attempts"]:
            job["status"] = "pending"
            job["available_at"] = deadline + job["retry_delay"] * job["attempts"]
        else:
            job["status"] = "failed"
        receipts.invalidate(state, token, "expired", job)
        audit.append(state, job, "lease_expired", now,
                     {"deadline": deadline, "retry_at": job["available_at"] if job["status"] == "pending" else None})
        result.append({"workflow": job["workflow"], "job": job["id"], "attempt": job["attempts"],
                       "status": job["status"], "available_at": job["available_at"]})
    return result
''')

module("snapshots.py", '''
"""Snapshot migration never invents a deadline for an existing worker."""
import json
from pathlib import Path

from .codec import clone, resources
from .errors import WorkflowError, require
from .graph import topological
from .model import empty_state, validate_state
from .resources import validate_usage


def load_snapshot(snapshot=None, capacity=None):
    if snapshot is None:
        return empty_state(resources({"cpu": 2, "gpu": 1} if capacity is None else capacity,
                                     "capacity", allow_zero=True))
    require(isinstance(snapshot, dict), "SNAPSHOT", "snapshot must be an object")
    value = clone(snapshot)
    require(value.get("schema") in {1, 2}, "SNAPSHOT", "unsupported snapshot schema")
    if value["schema"] == 1:
        value["schema"] = 2
        for workflow in value.get("workflows", {}).values():
            for job in workflow.get("jobs", {}).values():
                if job.get("active") is not None:
                    job["active"].setdefault("expires_at", None)
    if capacity is not None:
        require(capacity == value.get("capacity"), "SNAPSHOT", "cannot override restored capacity")
    try:
        resources(value["capacity"], "capacity", allow_zero=True)
        result = validate_state(value)
        for workflow in result["workflows"].values():
            topological(sorted(workflow["jobs"].values(), key=lambda job: job["order"]))
        validate_usage(result)
        return result
    except (KeyError, TypeError) as exc:
        raise WorkflowError("SNAPSHOT", "malformed snapshot") from exc


def dump_snapshot(state):
    return clone(state)


def read_file(path):
    try:
        return load_snapshot(json.loads(Path(path).read_text(encoding="utf-8")))
    except (ValueError, OSError) as exc:
        if isinstance(exc, WorkflowError):
            raise
        raise WorkflowError("SNAPSHOT", "cannot read snapshot") from exc


def write_file(path, state):
    destination = Path(path)
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        temporary.write_text(json.dumps(state, sort_keys=True, indent=2, ensure_ascii=False) + "\\n",
                             encoding="utf-8")
        temporary.replace(destination)
    finally:
        if temporary.exists():
            temporary.unlink()
''')

module("engine.py", '''
"""Public transaction facade. No wall-clock calls or external side effects."""
from . import audit, receipts, resources, transitions
from .codec import clone, json_value, text
from .graph import blocked_by
from .model import all_jobs, check_time, job_view, locate
from .snapshots import dump_snapshot, load_snapshot


class Engine:
    def __init__(self, capacity=None, snapshot=None):
        self._state = load_snapshot(snapshot, capacity)

    def snapshot(self):
        return dump_snapshot(self._state)

    def _transaction(self, now, transition, *args, **kwargs):
        check_time(self._state, now)
        staged = clone(self._state)
        result = transition(staged, *args, now=now, **kwargs)
        staged["clock"] = now
        self._state = staged
        return clone(result)

    def submit(self, workflow, jobs, now=0):
        return self._transaction(now, transitions.submit, workflow, clone(jobs))

    def claim(self, worker, now, limit=1, lease_for=30):
        return self._transaction(now, transitions.claim, worker, limit=limit, lease_for=lease_for)

    def complete(self, token, result, now):
        result = json_value(result)
        prior = receipts.replay(self._state, token, "complete", result)
        if prior is not None:
            return prior
        return self._transaction(now, transitions.settle, token, "complete", result)

    def fail(self, token, error, now):
        error = json_value(error)
        prior = receipts.replay(self._state, token, "fail", error)
        if prior is not None:
            return prior
        return self._transaction(now, transitions.settle, token, "fail", error)

    def cancel(self, workflow, job, now, cascade=False):
        return self._transaction(now, transitions.cancel, workflow, job, cascade=cascade)

    def get_job(self, workflow, job):
        return job_view(locate(self._state, workflow, job))

    def list_jobs(self, workflow=None, status=None):
        jobs = sorted(all_jobs(self._state), key=lambda job: job["order"])
        return [job_view(job) for job in jobs if (workflow is None or job["workflow"] == workflow)
                and (status is None or job["status"] == status)]

    def events(self, since=0, limit=100):
        return audit.page(self._state, since, limit)

    def resources(self):
        return {"capacity": clone(self._state["capacity"]), "used": resources.usage(self._state),
                "available": resources.available(self._state)}

    def explain(self, workflow, key):
        job = locate(self._state, workflow, key)
        blockers = blocked_by(self._state["workflows"][workflow], job)
        return {"status": job["status"], "depends_on": blockers,
                "available_at": job["available_at"], "clock": self._state["clock"],
                "resource_fit": resources.fits(self._state["capacity"], resources.usage(self._state), job["resources"])}

    def summary(self):
        states = {name: 0 for name in ["pending", "running", "succeeded", "failed", "cancelled"]}
        for job in all_jobs(self._state):
            states[job["status"]] += 1
        return {"clock": self._state["clock"], "workflows": len(self._state["workflows"]),
                "states": states, "events": audit.counts(self._state), "resources": self.resources()}

    def renew(self, token, worker, now, extend_by):
        return self._transaction(now, transitions.renew, token, worker, extend_by=extend_by)

    def reconcile(self, now):
        return self._transaction(now, transitions.reconcile)
''')

module("cli.py", '''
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
        destination.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\\n")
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
''')


MODULES["codec.py"] += '''

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)
'''
MODULES["receipts.py"] = MODULES["receipts.py"].replace('from .codec import clone, decode_token', 'from .codec import canonical, clone, decode_token')
MODULES["receipts.py"] = MODULES["receipts.py"].replace('prior["value"] == value', 'canonical(prior["value"]) == canonical(value)')

MODULES["graph.py"] += '''

def layers(specifications):
    """Return dependency-depth bands in stable declaration order.

    A band is a useful display grouping, not permission to run all its
    members: the scheduler must still check current resources and status.
    """
    by_id = {job["id"]: job for job in specifications}
    ordered = topological(specifications)
    depth = {}
    for key in ordered:
        dependencies = by_id[key]["depends"]
        depth[key] = 1 + max((depth[parent] for parent in dependencies), default=-1)
    result = []
    for level in range(max(depth.values(), default=-1) + 1):
        result.append([job["id"] for job in specifications if depth[job["id"]] == level])
    return result


def upstream(specifications, target):
    """Find all ancestors without including unrelated branches or the target."""
    by_id = {job["id"]: job for job in specifications}
    require(target in by_id, "NOT_FOUND", "job does not exist")
    ordered = topological(specifications)
    selected = set()
    pending = list(by_id[target]["depends"])
    while pending:
        key = pending.pop()
        if key in selected:
            continue
        selected.add(key)
        pending.extend(by_id[key]["depends"])
    return [key for key in ordered if key in selected]
'''

MODULES["transitions.py"] = MODULES["transitions.py"].replace('\ndef renew(', '''
def admin_batch(state, commands, now):
    require(isinstance(commands, list) and bool(commands), "INVALID", "commands must be a nonempty list")
    require(len(commands) <= 100, "INVALID", "at most 100 administrative commands")
    results = []
    for command in commands:
        require(isinstance(command, dict), "INVALID", "administrative command must be an object")
        if command.get("action") == "submit":
            require(set(command) == {"action", "workflow", "jobs"}, "INVALID", "invalid submit command")
            results.append(submit(state, command["workflow"], command["jobs"], now))
        elif command.get("action") == "cancel":
            require({"action", "workflow", "job"} <= set(command) <= {"action", "workflow", "job", "cascade"},
                    "INVALID", "invalid cancel command")
            require(type(command.get("cascade", False)) is bool, "INVALID", "cascade must be a boolean")
            results.append(cancel(state, command["workflow"], command["job"], now,
                                  cascade=command.get("cascade", False)))
        else:
            require(False, "INVALID", "unknown administrative command")
    return results


def renew(''')

MODULES["engine.py"] = MODULES["engine.py"].replace('    def get_job(', '''    def apply(self, commands, now):
        return self._transaction(now, transitions.admin_batch, clone(commands))

    def get_job(''')

MODULES["engine.py"] = MODULES["engine.py"].replace('    def renew(', '''    def workflow_report(self, workflow):
        text(workflow, "workflow")
        jobs = self.list_jobs(workflow)
        statuses = {name: [] for name in ["pending", "running", "succeeded", "failed", "cancelled"]}
        for job in jobs:
            statuses[job["status"]].append(job["id"])
        waiting = []
        ready = []
        for job in jobs:
            if job["status"] != "pending":
                continue
            reason = self.explain(workflow, job["id"])
            if not reason["depends_on"] and reason["available_at"] <= reason["clock"]:
                ready.append(job["id"])
            else:
                waiting.append({"job": job["id"], "depends_on": reason["depends_on"],
                                "available_at": reason["available_at"]})
        return {"workflow": workflow, "states": statuses, "ready": ready,
                "waiting": waiting, "attempts": sum(job["attempts"] for job in jobs),
                "results": {job["id"]: clone(job["result"]) for job in jobs
                            if job["status"] == "succeeded"}}

    def outcome_history(self, workflow, job):
        locate(self._state, workflow, job)
        results = []
        for token, outcome in self._state["outcomes"].items():
            receipt = outcome["receipt"]
            if receipt["workflow"] == workflow and receipt["id"] == job:
                results.append({"token": token, "kind": outcome["kind"],
                                "attempt": receipt["attempts"], "value": clone(outcome["value"]),
                                "status": receipt["status"]})
        return sorted(results, key=lambda row: row["attempt"])

    def renew(''')

MODULES["cli.py"] = MODULES["cli.py"].replace('    if action == "summary":', '''    if action == "apply":
        return engine.apply(request["commands"], request["now"])
    if action == "report":
        return engine.workflow_report(request["workflow"])
    if action == "history":
        return engine.outcome_history(request["workflow"], request["job"])
    if action == "summary":''')


def stage1_sources():
    values = copy.deepcopy(MODULES)
    values["model.py"] = values["model.py"].replace('"schema": 2', '"schema": 1').replace('state["schema"] == 2', 'state["schema"] == 1')
    values["model.py"] = values["model.py"].replace('    if "expires_at" in active:\n        result["expires_at"] = active["expires_at"]\n', '')
    values["receipts.py"] = values["receipts.py"].replace('    require(prior["kind"] != "stale", "STALE_TOKEN", "lease was invalidated")\n', '')
    values["receipts.py"] = values["receipts.py"].replace('    require(token not in state["outcomes"], "STALE_TOKEN", "token is no longer active")\n', '')
    values["receipts.py"] = values["receipts.py"].split('\ndef invalidate(')[0]
    values["transitions.py"] = values["transitions.py"].split('\ndef renew(')[0]
    values["transitions.py"] = values["transitions.py"].replace('def claim(state, worker, now, limit, lease_for=30):', 'def claim(state, worker, now, limit):')
    values["transitions.py"] = values["transitions.py"].replace('    integer(lease_for, "lease_for", 1)\n', '')
    values["transitions.py"] = values["transitions.py"].replace(', "expires_at": now + lease_for', '')
    values["transitions.py"] = values["transitions.py"].replace('    deadline = job["active"].get("expires_at")\n    require(deadline is None or now < deadline, "EXPIRED", "lease deadline has passed")\n', '')
    start = values["transitions.py"].index('def cancel(')
    after = values["transitions.py"][values["transitions.py"].index('\ndef admin_batch('):]
    after = after.replace('require({"action", "workflow", "job"} <= set(command) <= {"action", "workflow", "job", "cascade"},', 'require(set(command) == {"action", "workflow", "job"},')
    after = after.replace('            require(type(command.get("cascade", False)) is bool, "INVALID", "cascade must be a boolean")\n', '')
    after = after.replace('now,\n                                  cascade=command.get("cascade", False)', 'now')
    values["transitions.py"] = values["transitions.py"][:start] + '''def cancel(state, workflow, key, now):
    job = locate(state, workflow, key)
    if job["status"] == "cancelled":
        return job_view(job)
    require(job["status"] != "running", "RUNNING", "cannot cancel a running worker")
    require(job["status"] == "pending", "TERMINAL", "job already reached a terminal state")
    job["status"] = "cancelled"
    audit.append(state, job, "cancelled", now)
    return job_view(job)
''' + after
    values["engine.py"] = values["engine.py"].split('\n    def renew(')[0]
    values["engine.py"] = values["engine.py"].replace('def claim(self, worker, now, limit=1, lease_for=30):', 'def claim(self, worker, now, limit=1):')
    values["engine.py"] = values["engine.py"].replace(', lease_for=lease_for', '')
    values["engine.py"] = values["engine.py"].replace('def cancel(self, workflow, job, now, cascade=False):', 'def cancel(self, workflow, job, now):')
    values["engine.py"] = values["engine.py"].replace(', cascade=cascade', '')
    values["snapshots.py"] = values["snapshots.py"].replace('value.get("schema") in {1, 2}', 'value.get("schema") == 1')
    start = values["snapshots.py"].index('    if value["schema"] == 1:')
    end = values["snapshots.py"].index('    if capacity is not None:', start)
    values["snapshots.py"] = values["snapshots.py"][:start] + values["snapshots.py"][end:]
    values["snapshots.py"] = values["snapshots.py"].replace('"""Snapshot migration never invents a deadline for an existing worker."""', '"""Portable state snapshots retain active workers and settled receipts."""')
    return values


def original_sources():
    values = stage1_sources()
    values["engine.py"] = values["engine.py"].replace('staged = clone(self._state)', 'staged = self._state')
    values["transitions.py"] = values["transitions.py"].replace('ready.sort(key=lambda job: (-job["priority"], job["order"], job["id"]))', 'ready.sort(key=lambda job: (job["priority"], job["id"]))')
    values["transitions.py"] = values["transitions.py"].replace('            continue\n        job["attempts"] += 1', '            break\n        job["attempts"] += 1')
    values["transitions.py"] = values["transitions.py"].replace('now + job["retry_delay"] * job["attempts"]', 'now + job["retry_delay"]')
    values["graph.py"] = values["graph.py"].replace('all(workflow["jobs"][key]["status"] == "succeeded" for key in job["depends"])', 'all(workflow["jobs"][key]["status"] in {"succeeded", "failed", "cancelled"} for key in job["depends"])')
    values["receipts.py"] = values["receipts.py"].replace('return clone(prior["receipt"])', 'workflow, key, _, _ = decode_token(token)\n    return job_view(locate(state, workflow, key))')
    values["audit.py"] = values["audit.py"].replace('remaining[:limit]', 'remaining')
    return values


def write_project(path, sources):
    package = path / "workflowq"
    package.mkdir(parents=True, exist_ok=True)
    for name, source in sources.items():
        (package / name).write_text(source)


def main():
    write_project(BASE / "project", original_sources())
    write_project(BASE / "private" / "reference_stage1", stage1_sources())
    write_project(BASE / "private" / "reference_stage2", MODULES)
    print(json.dumps({"modules": len(MODULES), "stage1_lines": sum(len(v.splitlines()) for v in stage1_sources().values()),
                      "stage2_lines": sum(len(v.splitlines()) for v in MODULES.values())}))


if __name__ == "__main__":
    main()
