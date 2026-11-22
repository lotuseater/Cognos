from domain import apply_page
def run(payload):
    pages=payload.get("pages",[]);index={}
    if not isinstance(pages,list):return {"rows":[],"visited":[],"error":"invalid_page"}
    for page in pages:
        if not isinstance(page,dict):return {"rows":[],"visited":[],"error":"invalid_page"}
        cursor=page.get("cursor")
        if cursor is not None and not isinstance(cursor,str):return {"rows":[],"visited":[],"error":"invalid_page"}
        if cursor in index:return {"rows":[],"visited":[],"error":"duplicate_cursor"}
        index[cursor]=page
    state={};visited=[];seen=set();cursor=payload.get("start")
    while True:
        if cursor in seen:return finish(state,visited,"cycle")
        if cursor not in index:return finish(state,visited,"missing")
        page=index[cursor];nxt=page.get("next")
        if nxt is not None and not isinstance(nxt,str):return finish(state,visited,"invalid_page")
        candidate,error=apply_page(state,page.get("items"))
        if error:return finish(state,visited,error)
        state=candidate;visited.append(cursor);seen.add(cursor)
        if nxt is None:return finish(state,visited,None)
        cursor=nxt
def finish(state,visited,error):
    rows=[{"id":key,"version":value["version"],"value":value["value"]} for key,value in sorted(state.items()) if not value["deleted"]]
    return {"rows":rows,"visited":visited,"error":error}
