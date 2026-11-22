"""Archived human-readable snapshot format, not the current JSON stream."""
def entry_line(name, value):
    return name + '=' + repr(value)
