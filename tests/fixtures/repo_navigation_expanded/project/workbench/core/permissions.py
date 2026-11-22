def permission_name(raw):
    """Known aliases normalize to read/write/execute; unknown strings are ignored."""
    aliases = {'read': 'read', 'r': 'read', 'view': 'read',
               'write': 'write', 'w': 'write', 'edit': 'write',
               'execute': 'execute', 'x': 'execute'}
    return aliases.get(raw)

def permission_delta(resource, action, granted):
    """A delta is (operation, resource, R/W/X), not a boolean map."""
    code = {'read': 'R', 'write': 'W', 'execute': 'X'}[action]
    return ('grant' if granted else 'revoke', resource, code)
