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


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)
