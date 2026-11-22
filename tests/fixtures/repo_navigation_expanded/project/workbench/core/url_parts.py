from urllib.parse import unquote

def route_parts(path):
    """Ignore query text and redundant slashes; percent-decode after splitting."""
    return [unquote(part) for part in path.split('?', 1)[0].split('/') if part]
