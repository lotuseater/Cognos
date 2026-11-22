class RetryableFault(Exception):
    """A recognized temporary failure; only this type may be retried."""

class PermanentFault(Exception):
    """A recognized terminal failure; never retry it."""

def success_reply(value, attempts):
    """Successful None/False/0 values remain successful."""
    return {'ok': True, 'attempts': attempts, 'value': value}

def fault_reply(error, attempts):
    """Return the final recognized error, retaining its actual message."""
    return {'ok': False, 'attempts': attempts,
            'kind': 'retryable' if isinstance(error, RetryableFault) else 'permanent',
            'message': str(error)}
