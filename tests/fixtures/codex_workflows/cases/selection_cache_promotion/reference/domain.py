def identity(tenant,key):
    if not isinstance(tenant,str) or not tenant.strip() or not isinstance(key,str) or not key:raise ValueError("invalid")
    return tenant.strip().lower(),key
def integer(value):
    if type(value) is not int or not 0<=value<=1000000:raise ValueError("invalid")
    return value
