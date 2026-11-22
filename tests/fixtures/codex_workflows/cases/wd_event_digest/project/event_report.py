from event_dates import utc_day
from event_grouping import first_events, aggregate
def summarize(events, day):
    eligible = (e for e in first_events(events)
                if e["level"].upper() == "ERROR" and utc_day(e["stamp"]) == day)
    return aggregate(eligible)
