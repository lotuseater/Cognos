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
