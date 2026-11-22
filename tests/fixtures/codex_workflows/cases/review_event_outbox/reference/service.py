from domain import valid_post
def run(payload):
    balances={};events={};results=[]
    for op in payload.get("ops",[]):
        if not isinstance(op,list) or not op:
            results.append("INVALID");continue
        if op[0]=="post" and len(op)==4:
            _,key,account,amount=op
            if not valid_post(key,account,amount):results.append("INVALID");continue
            previous=events.get(key)
            if previous is not None:
                results.append("EXISTS" if previous["account"]==account and previous["amount"]==amount else "CONFLICT");continue
            events[key]={"account":account,"amount":amount,"sent":False}
            balances[account]=balances.get(account,0)+amount;results.append("POSTED")
        elif op[0]=="ack" and len(op)==2 and isinstance(op[1],str):
            event=events.get(op[1])
            if event is None:results.append("MISSING")
            elif event["sent"]:results.append("ALREADY")
            else:event["sent"]=True;results.append("ACKED")
        elif op[0]=="balance" and len(op)==2 and isinstance(op[1],str):
            results.append(balances.get(op[1],0))
        elif op[0]=="pending" and len(op)==1:
            results.append([key for key,event in events.items() if not event["sent"]])
        else:results.append("INVALID")
    return {"results":results,"balances":balances,"pending":[key for key,event in events.items() if not event["sent"]]}
