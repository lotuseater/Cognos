def aggregate(values):
    count=len(values)
    total=sum(values)
    return dict(count=count,sum=total,average=total/count if count else None)
def run_query(payload):
    request=payload.get("request",{})
    offset,limit=request.get("offset",0),request.get("limit",100)
    minimum=request.get("minimum")
    if any(type(x) not in (int,float) or (type(x) is float and not x.is_integer()) or x<0 for x in (offset,limit)) or (minimum is not None and (type(minimum) not in (int,float) or (type(minimum) is float and not minimum.is_integer()))):
        raise ValueError("invalid request")
    offset,limit=int(offset),int(limit)
    groups,values={},[]
    for row in payload["rows"]:
        if minimum is None or row["value"]>=minimum:
            groups.setdefault(row["team"],[]).append(row["value"])
            values.append(row["value"])
    rows=[dict(team=key,**aggregate(groups[key])) for key in sorted(groups)]
    return dict(groups=rows[offset:offset+limit],total_groups=len(rows),totals=aggregate([r["sum"] for r in rows[offset:offset+limit]]))
