def split_record(text):
    """Split a string on unescaped |; a backslash quotes the next character.

    Return None for a non-string or dangling escape. Empty fields are valid.
    """
    if not isinstance(text, str):
        return None
    result, current, escaped = [], [], False
    for char in text:
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == "|":
            result.append("".join(current))
            current = []
        else:
            current.append(char)
    if escaped:
        return None
    return result + ["".join(current)]

def ascii_integer(text):
    """Return a signed ASCII integer, or None; surrounding whitespace is invalid."""
    if not isinstance(text, str) or not text:
        return None
    digits = text[1:] if text[:1] in ("+", "-") else text
    if not digits or any(char < "0" or char > "9" for char in digits):
        return None
    return int(text)
