def setting_key(raw):
    """A nonempty dotted ASCII key: trim, lowercase, and change hyphens to underscores.

    Each component must contain only ASCII letters, digits, or underscores.
    Empty components and non-string keys are invalid and return None.
    """
    if not isinstance(raw, str):
        return None
    key = raw.strip().lower().replace('-', '_')
    parts = key.split('.')
    allowed = 'abcdefghijklmnopqrstuvwxyz0123456789_'
    if any(not part or any(ch not in allowed for ch in part) for part in parts):
        return None
    return key
