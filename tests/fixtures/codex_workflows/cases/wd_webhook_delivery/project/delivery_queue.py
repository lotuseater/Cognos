from delivery_transport import send_one
def deliver(events, sender, max_attempts=3):
    results=[]
    for event in events:
        results.append(send_one(event,sender,max_attempts))
        if results[-1]["status"] == "failed":
            break
    return results
