def register_fields(layout):
    """Layout rows are (name, positive width, default unsigned value).

    Fields have unique names and occupy consecutive bits, least-significant
    first. Return (name, offset, width, default) rows and total bit count.
    """
    offset, fields = 0, []
    for name, width, default in layout:
        fields.append((name, offset, width, default))
        offset += width
    return fields, offset

def field_bits(value, width):
    """Validate unsigned range and reject bool/non-int; return value or raise ValueError."""
    if type(value) is not int or value < 0 or value >= (1 << width):
        raise ValueError('field value outside unsigned range')
    return value

def register_bytes(word, total_bits):
    """Little-endian bytes, rounded up to whole bytes; an empty layout yields b''."""
    return word.to_bytes((total_bits + 7) // 8, 'little')
