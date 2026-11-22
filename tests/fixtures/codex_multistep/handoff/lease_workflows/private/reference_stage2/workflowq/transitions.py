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
