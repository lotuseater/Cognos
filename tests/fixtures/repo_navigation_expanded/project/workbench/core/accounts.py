def read_account(record):
    """Decode version 1 or 2 accounts to (id, name, active); invalid input -> None.

    V1 uses id/label/active. V2 uses account.key, account.profile.name,
    and account.suspended. Missing names are ''; missing active is False
    in V1, while missing suspended is True in V2.
    """
    if not isinstance(record, dict):
        return None
    try:
        if record.get('version') == 1:
            ident, name, active = record['id'], record.get('label', ''), record.get('active', False)
        elif record.get('version') == 2:
            source = record['account']
            ident = source['key']
            name = source.get('profile', {}).get('name', '')
            active = not source.get('suspended', True)
        else:
            return None
        if type(ident) is not int or ident < 0 or not isinstance(name, str) or type(active) is not bool:
            return None
        return ident, name, active
    except (KeyError, TypeError, AttributeError):
        return None

def account_cell(account, column):
    """Requested columns are id/name/active, in that order in the internal tuple."""
    return account[{'id': 0, 'name': 1, 'active': 2}[column]]

def account_table(columns, rows):
    """The public table copies column names and exposes each row as a tuple."""
    return {'columns': list(columns), 'rows': [tuple(row) for row in rows]}
