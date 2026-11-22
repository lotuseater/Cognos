def parse_modules(raw):
    return {item["name"]:{"deps":item.get("deps",[]),"enabled":item.get("enabled",True)} for item in raw}
