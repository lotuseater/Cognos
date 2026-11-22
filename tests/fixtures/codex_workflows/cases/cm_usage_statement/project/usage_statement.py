from usage_selection import selected
from usage_pricing import charge
def make_statement(events, month, plans):
    totals={}
    for event in selected(events,month):
        account=event["account"].lower()
        totals[account]=totals.get(account,0)+event["units"]
    rows=[charge(account,totals[account],plans) for account in sorted(totals)]
    return dict(month=month,accounts=rows,total_cents=sum(row["charge_cents"] for row in rows))
