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
