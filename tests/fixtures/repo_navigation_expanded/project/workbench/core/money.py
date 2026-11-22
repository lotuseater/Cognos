from workbench.core.numeric_text import parse_cents


def money_change(operation):
    """Read 'in:amount' or 'out:amount' into signed cents; invalid -> None."""
    if not isinstance(operation, str) or operation.count(':') != 1:
        return None
    kind, raw = operation.split(':')
    amount = parse_cents(raw)
    if amount is None or kind not in ('in', 'out'):
        return None
    return amount if kind == 'in' else -amount

def transaction_reply(balance, failed_at=None, reason=None):
    """A failure reports the ORIGINAL balance, zero-based index, and reason."""
    return {'committed': reason is None, 'balance': balance,
            'failed_at': failed_at, 'reason': reason}
