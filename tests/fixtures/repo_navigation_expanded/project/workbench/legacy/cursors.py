"""Deprecated page-number cursors, unrelated to current record-key cursors."""
def parse_cursor(token):
    return int(token or '0')
