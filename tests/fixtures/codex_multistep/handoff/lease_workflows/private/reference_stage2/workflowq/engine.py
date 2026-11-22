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

    def apply(self, commands, now):
        return self._transaction(now, transitions.admin_batch, clone(commands))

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

    def workflow_report(self, workflow):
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

    def renew(self, token, worker, now, extend_by):
        return self._transaction(now, transitions.renew, token, worker, extend_by=extend_by)

    def reconcile(self, now):
        return self._transaction(now, transitions.reconcile)
