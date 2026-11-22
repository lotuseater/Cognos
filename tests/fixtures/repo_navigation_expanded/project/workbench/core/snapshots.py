import json

def scalar_cell(value):
    """Encode None, bool, int, or str as a (kind, text) pair; bool precedes int."""
    if value is None:
        return ('null', '')
    if type(value) is bool:
        return ('flag', '1' if value else '0')
    if type(value) is int:
        return ('integer', str(value))
    if isinstance(value, str):
        return ('text', value)
    raise TypeError('unsupported snapshot scalar')

def entry_line(name, cell):
    """One compact UTF-8 JSON record plus newline; preserve non-ASCII characters."""
    row = {'name': name, 'kind': cell[0], 'text': cell[1]}
    return json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n'
