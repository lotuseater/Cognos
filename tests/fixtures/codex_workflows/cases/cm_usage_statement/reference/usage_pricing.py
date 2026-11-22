def charge(account, units, plans):
    plan=plans.get(account,{})
    free=plan.get("free_units",0)
    billable=max(0,units-free)
    return dict(account=account,units=units,free_units=free,
                billable_units=billable,charge_cents=billable*plan.get("price_cents",100))
