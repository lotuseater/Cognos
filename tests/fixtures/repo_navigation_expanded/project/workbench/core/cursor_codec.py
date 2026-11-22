from urllib.parse import quote

def cursor_text(key):
    """Percent-encode the identifier, including colons and slashes."""
    return str(key[0]) + ':' + quote(key[1], safe='')
