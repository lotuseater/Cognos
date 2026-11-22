def parse_cents(raw):
    """A nonnegative ASCII amount with exactly two decimal places, or None."""
    if not isinstance(raw, str) or raw.count('.') != 1:
        return None
    whole, cents = raw.split('.')
    if not whole or len(cents) != 2 or any(ch < '0' or ch > '9' for ch in whole + cents):
        return None
    return int(whole) * 100 + int(cents)
