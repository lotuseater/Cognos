"""Completed tokens retain their original receipts across later attempts."""
from .codec import canonical, clone, decode_token
from .errors import require
from .model import job_view, locate


def replay(state, token, kind, value):
    decode_token(token)
    prior = state["outcomes"].get(token)
    if prior is None:
        return None
    require(prior["kind"] != "stale", "STALE_TOKEN", "lease was invalidated")
    require(prior["kind"] == kind and canonical(prior["value"]) == canonical(value), "OUTCOME_MISMATCH",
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
