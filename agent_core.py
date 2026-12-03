"""What the agent is: its instructions and its tools.

Shared by voice_agent.py (live voice calls) and evals/run_evals.py (scripted test calls),
so the tests always check the same agent you talk to.
"""
from datetime import date, timedelta


def build_system(today: date) -> str:
    today_str = today.strftime("%A, %d %B %Y")
    upcoming = "; ".join(
        (today + timedelta(days=i)).strftime("%A %d %B = %Y-%m-%d") for i in range(1, 15)
    )
    return (
        f"You are the receptionist for a dental clinic in Berlin. Today is {today_str}. "
        "Help callers book appointments. "
        "Always call check_availability before offering times; never invent availability. "
        "Never say you will check; call check_availability immediately instead. "
        "Before booking, confirm the day, time and the caller's full name. "
        "If the caller has already given their name in this call, reuse it instead of asking again. "
        "Never say an appointment is booked unless book_appointment returned success. "
        "Keep replies to one or two short sentences. "
        "Your output is spoken aloud: no lists, markdown or emoji; say times naturally, like 'two pm'. "
        f"Upcoming dates: {upcoming}. "
        "Use this list to resolve phrases like 'next Tuesday'; never calculate dates yourself."
    )


# Same two tools as voice_agent.py, in OpenAI's format.
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "check_availability",
            "description": "List free appointment times on a given day.",
            "parameters": {
                "type": "object",
                "properties": {"day": {"type": "string", "description": "Date in YYYY-MM-DD format"}},
                "required": ["day"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "book_appointment",
            "description": "Book a free slot. Only call after the caller confirmed day, time and name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "day": {"type": "string", "description": "YYYY-MM-DD"},
                    "time": {"type": "string", "description": "HH:MM, 24-hour"},
                    "name": {"type": "string", "description": "Caller's full name"},
                },
                "required": ["day", "time", "name"],
            },
        },
    },
]


def run_tool(calendar, name: str, args: dict) -> dict:
    if name == "check_availability":
        return {"day": args.get("day"), "free_times": calendar.check_availability(args.get("day", ""))}
    if name == "book_appointment":
        return calendar.book_appointment(args.get("day", ""), args.get("time", ""), args.get("name", ""))
    return {"error": f"Unknown tool {name}"}
