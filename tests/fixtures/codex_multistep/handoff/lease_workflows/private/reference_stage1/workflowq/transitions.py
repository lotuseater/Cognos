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


def claim(state, worker, now, limit):
    text(worker, "worker")
    integer(limit, "limit", 1)
    require(limit <= 100, "INVALID", "claim limit exceeds 100")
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
        job["active"] = {"token": token, "worker": worker, "claimed_at": now}
        resources.reserve(used, job["resources"])
        audit.append(state, job, "claimed", now, {"worker": worker, "token": token})
        claimed.append(lease_view(job))
    return claimed


def settle(state, token, kind, value, now):
    job = receipts.active_job(state, token)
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


def cancel(state, workflow, key, now):
    job = locate(state, workflow, key)
    if job["status"] == "cancelled":
        return job_view(job)
    require(job["status"] != "running", "RUNNING", "cannot cancel a running worker")
    require(job["status"] == "pending", "TERMINAL", "job already reached a terminal state")
    job["status"] = "cancelled"
    audit.append(state, job, "cancelled", now)
    return job_view(job)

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
            require(set(command) == {"action", "workflow", "job"},
                    "INVALID", "invalid cancel command")
            results.append(cancel(state, command["workflow"], command["job"], now))
        else:
            require(False, "INVALID", "unknown administrative command")
    return results

