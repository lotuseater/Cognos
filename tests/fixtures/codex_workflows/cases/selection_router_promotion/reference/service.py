from domain import compile_route,segments,match
def run(payload):
    try:routes=[compile_route(r) for r in payload.get("routes",[])]
    except (ValueError,TypeError):return {"error":"invalid_routes","responses":[]}
    responses=[]
    for request in payload.get("requests",[]):
        try:
            method=request.get("method")
            if not isinstance(method,str) or not method:raise ValueError("request")
            method=method.upper();parts=segments(request.get("path"),True)
        except (ValueError,TypeError,AttributeError):responses.append({"status":400});continue
        matches=[(r,match(r,parts)) for r in routes];matches=[(r,p) for r,p in matches if p is not None]
        eligible=[(r,p) for r,p in matches if r["method"]==method]
        if method=="HEAD" and not eligible:eligible=[(r,p) for r,p in matches if r["method"]=="GET"]
        if eligible:
            route,params=max(eligible,key=lambda rp:rp[0]["rank"]);responses.append({"status":200,"handler":route["handler"],"params":params})
        elif matches:
            allow={r["method"] for r,p in matches}
            if "GET" in allow:allow.add("HEAD")
            responses.append({"status":405,"allow":sorted(allow)})
        else:responses.append({"status":404})
    return {"error":None,"responses":responses}
