import copy
def append_new(output, seen, records):
    for record in records:
        if record["id"] not in seen:
            seen.add(record["id"])
            output.append(copy.deepcopy(record))
