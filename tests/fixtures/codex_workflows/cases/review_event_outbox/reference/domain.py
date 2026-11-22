def valid_post(event_id, account, amount):
    def identifier(value):
        return isinstance(value,str) and bool(value) and value.strip()==value
    return identifier(event_id) and identifier(account) and type(amount) is int and 1 <= amount <= 1000000
