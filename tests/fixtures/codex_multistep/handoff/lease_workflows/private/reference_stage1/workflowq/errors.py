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
