from workbench.core.url_parts import route_parts

from urllib.parse import unquote


def match_route(route, path):
    """Match literal, :name, or final *name segments; return params or None.

    The final wildcard accepts zero or more segments joined with '/'.
    Patterns are valid, with nonempty unique parameter names.
    """
    pattern, actual = route_parts(route['pattern']), route_parts(path)
    params, index = {}, 0
    for segment in pattern:
        if segment.startswith('*'):
            params[segment[1:]] = '/'.join(actual[index:])
            return params
        if index == len(actual):
            return None
        if segment.startswith(':'):
            params[segment[1:]] = actual[index]
        elif segment != actual[index]:
            return None
        index += 1
    return params if index == len(actual) else None

def route_priority(route):
    """Prefer more literal segments, then no wildcard, then more segments."""
    parts = route_parts(route['pattern'])
    return (sum(not part.startswith((':', '*')) for part in parts),
            int(not any(part.startswith('*') for part in parts)), len(parts))

def route_reply(route, params):
    return {'handler': route['name'], 'params': dict(params)}
