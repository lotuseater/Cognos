from workbench.core.cursor_codec import cursor_text

from urllib.parse import quote, unquote

def page_key(record):
    """Sort by integer stamp, then case-sensitive uid; keys are unique."""
    return record['stamp'], record['uid']

def parse_cursor(token):
    """None means before all records; valid tokens encode stamp:percent-escaped-uid."""
    if token is None:
        return None
    stamp, _, uid = token.partition(':')
    return int(stamp), unquote(uid)


def page_reply(records, next_key):
    """Project records to id/value; encode a continuation key or return None."""
    return {'items': [{'id': row['uid'], 'value': row['body']} for row in records],
            'next': None if next_key is None else cursor_text(next_key)}
