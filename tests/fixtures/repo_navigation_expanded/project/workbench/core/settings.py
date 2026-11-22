from workbench.core.setting_names import setting_key


def override_entry(raw_key, value):
    """Return (canonical key, value, erase), or None for an invalid key.

    Values are strings or None. Only None is a deletion; '' is a value.
    """
    key = setting_key(raw_key)
    return None if key is None else (key, value, value is None)
