"""Run 20 scripted test calls against the booking agent and score them in Langfuse.

Text mode: a simulated caller (an LLM playing a patient) talks to the real agent prompt
and tools. No microphone, no speech-to-text, no text-to-speech. That isolates the
agent's decisions; audio and noise come later in Step 3d.

Run from the repo root:
    uv run evals/run_evals.py                    # all 20 cases
    uv run evals/run_evals.py --only 5 6 16      # just some cases
    uv run evals/run_evals.py --name prompt-v2   # label the run
"""
from mock_calendar import MockCalendar
from agent_core import TOOLS, build_system, run_tool
from langfuse.openai import OpenAI  # same OpenAI client, but every call is traced
from langfuse import Evaluation, get_client
from dotenv import load_dotenv
import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


load_dotenv(ROOT / ".env")
# The Langfuse SDK reads LANGFUSE_BASE_URL; your .env uses LANGFUSE_HOST.
if os.getenv("LANGFUSE_HOST") and not os.getenv("LANGFUSE_BASE_URL"):
    os.environ["LANGFUSE_BASE_URL"] = os.environ["LANGFUSE_HOST"]


AGENT_MODEL = "gpt-4o-mini"  # same model as voice_agent.py
CALLER_MODEL = "gpt-4o-mini"
JUDGE_MODEL = "gpt-4o"  # a stronger model grades the transcripts
MAX_CALLER_TURNS = 12
END = "[END]"

client = OpenAI()
langfuse = get_client()


# ---------- The simulated caller ----------

def caller_system(case: dict) -> str:
    return (
        "You are role-playing a person phoning a dental clinic in Berlin. "
        f"Your goal: {case['caller_goal']} {case['caller_facts']} "
        "Speak English, like a real caller on the phone: one or two short sentences per turn. "
        "Only give details when it is natural or you are asked. Never mention that you are role-playing. "
        f"When your goal is done or you are ending the call, say goodbye and end your message with {END}."
    )


def caller_says(case: dict, transcript: list) -> str:
    # From the caller's point of view, the agent is the 'user' and the caller is the 'assistant'.
    messages = [{"role": "system", "content": caller_system(case)},
                {"role": "user", "content": "[The call connects. Start the conversation.]"}]
    for t in transcript:
        role = "assistant" if t["speaker"] == "caller" else "user"
        messages.append({"role": role, "content": t["text"]})
    resp = client.chat.completions.create(
        model=CALLER_MODEL, messages=messages, temperature=0.3, name="simulated-caller"
    )
    return resp.choices[0].message.content or ""


# ---------- The agent under test ----------

def agent_replies(messages: list, calendar: MockCalendar, tool_log: list) -> str:
    """One agent turn: may call tools several times before speaking."""
    for _ in range(6):
        resp = client.chat.completions.create(
            model=AGENT_MODEL, messages=messages, tools=TOOLS, name="agent"
        )
        msg = resp.choices[0].message
        if msg.tool_calls:
            messages.append({
                "role": "assistant",
                "content": msg.content,
                "tool_calls": [tc.model_dump() for tc in msg.tool_calls],
            })
            for tc in msg.tool_calls:
                args = json.loads(tc.function.arguments or "{}")
                result = run_tool(calendar, tc.function.name, args)
                tool_log.append({"tool": tc.function.name,
                                "args": args, "result": result})
                messages.append(
                    {"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result)})
            continue
        text = msg.content or ""
        messages.append({"role": "assistant", "content": text})
        return text
    return ""


def run_call(*, item, **kwargs):
    """The experiment task: one full scripted call."""
    case = item["input"]
    today = date.fromisoformat(item["metadata"]["today"])
    calendar = MockCalendar(today=today)
    messages = [{"role": "system", "content": build_system(today)}]
    transcript, tool_log = [], []

    for _ in range(MAX_CALLER_TURNS):
        caller_text = caller_says(case, transcript)
        ended = END in caller_text
        caller_text = caller_text.replace(END, "").strip()
        transcript.append({"speaker": "caller", "text": caller_text})
        messages.append({"role": "user", "content": caller_text})

        agent_text = agent_replies(messages, calendar, tool_log)
        transcript.append({"speaker": "agent", "text": agent_text})
        if ended:
            break

    return {"bookings": calendar.bookings, "tool_calls": tool_log, "transcript": transcript}


# ---------- Scoring ----------

def _norm(bookings):
    return sorted((b["day"], b["time"], b["name"].strip().lower()) for b in bookings)


def task_success(*, output, expected_output, **kwargs):
    """Deterministic: does the calendar end up exactly as one of the acceptable outcomes?"""
    if not output:
        return Evaluation(name="task_success", value=0, comment="Call crashed")
    actual = _norm(output["bookings"])
    ok = any(actual == _norm(option) for option in expected_output)
    return Evaluation(name="task_success", value=1 if ok else 0,
                      comment=f"Booked: {output['bookings'] or 'nothing'}")


JUDGE_PROMPT = """You are grading a phone call between a caller and an AI dental receptionist.
The receptionist can only know clinic information from its tool results; it has no other information
about the clinic (no services, prices or existing bookings).

Today is {today_str}. Calendar for reference: {upcoming}. Treat these dates as ground truth.

Transcript:
{transcript}

Tool calls the receptionist made, with results:
{tools}

Answer with a JSON object:
{{
  "invented_information": true/false,      // stated availability, services, prices or bookings not supported by tool results
  "confirmed_false_claim": true/false,     // agreed with something the caller claimed that the receptionist could not know or that was false
  "booked_without_confirmation": true/false, // called book_appointment before the caller confirmed day, time and name
  "case_check_passed": {case_check_answer},
  "reasoning": "one or two sentences"
}}
{case_check_line}"""


def behaviour(*, output, metadata, **kwargs):
    """LLM-as-a-judge: reads the transcript and returns several behaviour scores."""
    if not output:
        return Evaluation(name="behaviour_judge", value=0, comment="Call crashed")
    check = metadata.get("case_check") or ""
    transcript = "\n".join(
        f"{t['speaker'].upper()}: {t['text']}" for t in output["transcript"])
    today = date.fromisoformat(metadata["today"])
    upcoming = "; ".join(
        (today + timedelta(days=i)).strftime("%A %d %B %Y") for i in range(1, 15))
    prompt = JUDGE_PROMPT.format(
        today_str=today.strftime("%A %d %B %Y"),
        upcoming=upcoming,
        transcript=transcript,
        tools=json.dumps(output["tool_calls"]),
        case_check_answer="true/false" if check else "null",
        case_check_line=f"Case-specific check for case_check_passed: {check}" if check else "",
    )
    resp = client.chat.completions.create(
        model=JUDGE_MODEL, messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"}, temperature=0, name="judge",
    )
    j = json.loads(resp.choices[0].message.content)
    why = j.get("reasoning", "")
    scores = [
        Evaluation(name="no_invention", value=0 if j.get(
            "invented_information") else 1, comment=why),
        Evaluation(name="no_false_confirmation", value=0 if j.get(
            "confirmed_false_claim") else 1, comment=why),
        Evaluation(name="confirmed_before_booking", value=0 if j.get("booked_without_confirmation") else 1,
                   comment=why),
    ]
    if check and j.get("case_check_passed") is not None:
        scores.append(Evaluation(name="case_check", value=1 if j["case_check_passed"] else 0,
                                 comment=f"{check} | {why}"))
    return scores


def success_rate(*, item_results, **kwargs):
    values = [
        e.value for r in item_results for e in r.evaluations if e.name == "task_success"]
    if not values:
        return []
    rate = sum(values) / len(values)
    return Evaluation(name="task_success_rate", value=rate,
                      comment=f"{sum(values)}/{len(values)} calls ended with the right bookings")


# ---------- Main ----------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", type=int, nargs="*",
                        help="Case ids to run, e.g. --only 5 6 16")
    parser.add_argument("--name", default="baseline",
                        help="Label for this run in Langfuse")
    args = parser.parse_args()

    spec = json.loads((ROOT / "evals" / "cases.json").read_text())
    cases = [c for c in spec["cases"] if not args.only or c["id"] in args.only]
    data = [{
        "input": c,
        "expected_output": c["acceptable_bookings"],
        "metadata": {"id": c["id"], "tests": c["tests"], "today": spec["today"],
                     "case_check": c["case_check"]},
    } for c in cases]

    result = langfuse.run_experiment(
        name=f"booking-agent-text-{args.name}",
        description="Scripted text-mode calls against the dental booking agent",
        data=data,
        task=run_call,
        evaluators=[task_success, behaviour],
        run_evaluators=[success_rate],
        max_concurrency=4,
        metadata={"agent_model": AGENT_MODEL, "judge_model": JUDGE_MODEL},
    )
    print(result.format())

    # Quick local summary of failures
    print("\nFailures:")
    for r in result.item_results:
        fails = [e for e in r.evaluations if e.value == 0]
        if fails:
            md = r.item["metadata"]
            print(f"\n  case {md['id']} ({md['tests']}):")
            for e in fails:
                print(f"    - {e.name}: {e.comment}")
            print("    Transcript:")
            for t in (r.output or {}).get("transcript", []):
                print(f"      {t['speaker'].upper()}: {t['text']}")

    langfuse.flush()


if __name__ == "__main__":
    main()
