def charge(account,units,plans):
    plan=plans.get(account,{})
    return dict(account=account,units=units,free_units=0,billable_units=units,
                charge_cents=round(float(units)*plan.get("price_cents",100)))
