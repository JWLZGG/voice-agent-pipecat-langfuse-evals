"""Fake clinic calendar. Stands in for a real calendar/CRM API.

MockCalendar is a self-contained calendar, so every test call can get a fresh one.
The module-level functions at the bottom keep voice_agent.py working unchanged.
"""
from datetime import date, timedelta

OPEN_TIMES = ["09:00", "10:00", "11:00", "14:00", "15:00", "16:00"]


class MockCalendar:
    def __init__(self, today=None, verbose=False):
        self.today = today or date.today()
        self.verbose = verbose
        # day -> {time: None if free, else patient name}
        self.slots = {day: {t: None for t in OPEN_TIMES}
                      for day in self._next_weekdays()}
        # Pre-book some slots so the agent has to handle "that's taken"
        for day in list(self.slots)[:3]:
            self.slots[day]["10:00"] = "existing patient"
            self.slots[day]["16:00"] = "existing patient"
        self.bookings = []  # bookings made during this call

    def _next_weekdays(self, n=10):
        d, days = self.today, []
        while len(days) < n:
            d += timedelta(days=1)
            if d.weekday() < 5:
                days.append(d.isoformat())
        return days

    def check_availability(self, day: str) -> list[str]:
        if day not in self.slots:
            return []
        return [t for t, who in self.slots[day].items() if who is None]

    def book_appointment(self, day: str, time: str, name: str) -> dict:
        if len(name.split()) < 2:
            return {"success": False, "reason": "Need the caller's full name (first and last). Ask for it."}
        if day not in self.slots or time not in self.slots[day]:
            return {"success": False, "reason": "No such slot."}
        if self.slots[day][time] is not None:
            return {"success": False, "reason": "Slot already taken."}
        self.slots[day][time] = name
        self.bookings.append({"day": day, "time": time, "name": name})
        if self.verbose:
            print(f"📅 BOOKED: {name} on {day} at {time}")
        return {"success": True, "day": day, "time": time, "name": name}


# Used by voice_agent.py (live calls)
_default = MockCalendar(verbose=True)


def check_availability(day: str) -> list[str]:
    return _default.check_availability(day)


def book_appointment(day: str, time: str, name: str) -> dict:
    return _default.book_appointment(day, time, name)
