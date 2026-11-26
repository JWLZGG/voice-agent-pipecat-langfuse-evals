"""Fake clinic calendar. Stands in for a real calendar/CRM API."""
from datetime import date, timedelta

OPEN_TIMES = ["09:00", "10:00", "11:00", "14:00", "15:00", "16:00"]


def _next_weekdays(n=10):
    d, days = date.today(), []
    while len(days) < n:
        d += timedelta(days=1)
        if d.weekday() < 5:
            days.append(d.isoformat())
    return days


# day -> {time: None if free, else patient name}
CALENDAR = {day: {t: None for t in OPEN_TIMES} for day in _next_weekdays()}

# Pre-book some slots so the agent has to handle "that's taken"
for day in list(CALENDAR)[:3]:
    CALENDAR[day]["10:00"] = "existing patient"
    CALENDAR[day]["16:00"] = "existing patient"


def check_availability(day: str) -> list[str]:
    if day not in CALENDAR:
        return []
    return [t for t, who in CALENDAR[day].items() if who is None]


def book_appointment(day: str, time: str, name: str) -> dict:
    if day not in CALENDAR or time not in CALENDAR[day]:
        return {"success": False, "reason": "No such slot."}
    if CALENDAR[day][time] is not None:
        return {"success": False, "reason": "Slot already taken."}
    CALENDAR[day][time] = name
    print(f"📅 BOOKED: {name} on {day} at {time}")
    return {"success": True, "day": day, "time": time, "name": name}
