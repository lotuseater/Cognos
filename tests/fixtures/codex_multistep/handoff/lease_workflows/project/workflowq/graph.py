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
    return all(workflow["jobs"][key]["status"] in {"succeeded", "failed", "cancelled"} for key in job["depends"])


def blocked_by(workflow, job):
    return [key for key in job["depends"] if workflow["jobs"][key]["status"] != "succeeded"]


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
