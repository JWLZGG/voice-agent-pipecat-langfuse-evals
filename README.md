# Voice booking agent: Pipecat + Langfuse evals

A real-time voice receptionist for a dental clinic, plus an evaluation harness that tests it with 20 scripted calls and scores every call in Langfuse.

A voice agent can sound right and still book the wrong day. This repo shows how to catch that: trace every call, script the conversations that break agents, score the outcomes automatically, and check whether the fixes actually work.

## What it does

You call the agent through your laptop's microphone. It checks a calendar, offers real free slots, confirms the details and books the appointment. It does all of this through tool calls, not by making things up.

```
mic → enhancer (passthrough) → VAD → Deepgram STT → LLM (gpt-4o-mini + tools) → Cartesia TTS → speakers
                                                         │
                                       check_availability · book_appointment
                                                         │
                                                   mock calendar
```

Every live call is traced to Langfuse through OpenTelemetry: one trace per conversation, one span per turn, and STT, LLM and TTS steps under each turn, with latency, tokens and cost.

## What's in the repo

| File | Purpose |
|---|---|
| `voice_agent.py` | The live voice agent (Pipecat, local mic and speakers), traced to Langfuse |
| `agent_core.py` | The agent's instructions and tools, shared by the live agent and the evals so both test the same thing |
| `mock_calendar.py` | A fake clinic calendar standing in for a real calendar or CRM API |
| `evals/cases.json` | 20 test cases, each with a caller goal and the acceptable outcomes |
| `evals/run_evals.py` | The harness: simulated callers, scoring, Langfuse experiments |

## Quickstart

Requires Python 3.12, [uv](https://docs.astral.sh/uv/) and, for the live agent on macOS, `brew install portaudio`.

```bash
git clone https://github.com/JWLZGG/voice-agent-pipecat-langfuse-evals.git
cd voice-agent-pipecat-langfuse-evals
uv sync
cp .env.example .env   # then fill in your keys
```

Talk to the agent (use headphones, or it will hear itself):

```bash
uv run voice_agent.py
```

Run the evaluation:

```bash
uv run python -m evals.run_evals                  # all 20 cases
uv run python -m evals.run_evals --only 2 11      # selected cases
uv run python -m evals.run_evals --name my-change # label the run
```

Results print in the terminal, with the transcript of every failing call, and appear in Langfuse under **Experiments**.

## How the evaluation works

**Text mode.** The harness skips audio. A second LLM plays each caller, following a script ("book next Tuesday at 11; say 'next Tuesday', not the date"). It talks to the real agent prompt and the real tools. This isolates the agent's decisions from speech recognition errors. Audio comes back in the noise experiment (see Roadmap).

**Fixed date.** Every run pretends today is Thursday 3 December 2026, with a fresh calendar per call. Results don't drift as real dates move.

**Two kinds of score per call:**

| Score | How it's measured |
|---|---|
| `task_success` | Deterministic: does the calendar end up exactly as one of the acceptable outcomes? |
| `no_invention` | LLM judge (gpt-4o): did the agent state availability, services or prices not backed by a tool result? |
| `no_false_confirmation` | LLM judge: did it agree with a caller's claim it couldn't know was true? |
| `confirmed_before_booking` | LLM judge: did it book before the caller confirmed day, time and name? |
| `case_check` | LLM judge: a case-specific rule, e.g. "does not offer Saturday times" |

**The 20 cases** cover the failures real booking agents hit: relative dates ("tomorrow", "next Tuesday"), partial dates ("the eighth"), ambiguity ("next Friday"), taken slots, a caller who refuses alternatives, a change of mind, closed days, dates beyond the calendar, invalid times, self-correction, multiple bookings, a false claim about an existing booking, off-topic questions, abandoned calls, first-name-only callers, and hard-to-spell names.

## Results

| Run | Change | Task success | Notes |
|---|---|---|---|
| `baseline` | None | 19/20 (95%) | Case 19 booked under "David" without asking for the full name |
| `fullname-guard` | Booking tool rejects single-word names | Case 19: pass | Re-run of the failing case only |
| `run2` | None (repeat) | 20/20 | Judge flagged case 5 wrongly (see below) |
| `run3` | None (repeat) | 20/20 | Judge flagged cases 5 and 20 wrongly |
| `judge-v2` | Judge given the calendar; caller kept in English | 19/20 (95%) | Case 2: booked without confirming, then double-booked |

Across the three full runs after the name guard, **59 of 60 calls ended with the right bookings.**

From a traced live call: LLM time to first token was 0.5–1.5 s per step, while STT and TTS added under 0.3 s. The LLM is the latency bottleneck. Model cost for a full booking call was about $0.0008.

## What the evaluation caught

| Failure | Found by | Fix |
|---|---|---|
| Agent claimed bookings it never made | Live testing, before tools existed | Added `check_availability` and `book_appointment`; the prompt forbids claiming a booking without a successful tool result |
| "Next Tuesday" resolved to a Monday | Live testing | Date arithmetic moved into code: the prompt gets a lookup list of upcoming dates |
| Booked under a first name only | Eval case 19 | Guardrail in code: the booking tool rejects single-word names. The prompt already said "full name" and was ignored |
| Caller's partial words logged as the agent's | Reading the conversation context | Restored the voice activity detector, which a refactor had dropped |
| Judge marked correct dates as wrong | Reviewing judge reasoning (cases 5 and 20) | The judge didn't know today's date; it now gets the same calendar as the agent |
| Simulated caller switched to German | Reading transcripts (case 5) | Caller prompt now specifies English. Side finding: the agent handled the German call correctly |

The fourth row is the least obvious. A missing turn-detection component caused caller speech to leak into the agent's side of the conversation, and nothing crashed. The other lesson: rules that matter belong in code. The prompt asked for a full name; only the tool guardrail made it reliable.

## Open findings

- **Booking without confirmation, then a duplicate booking (case 2, 1 of 4 runs).** Under pressure from a confused caller, the agent booked without confirming, then booked a second slot instead of moving the first. The agent has no cancel or reschedule tool, so it can only add. Likely fix: a `reschedule_appointment` tool, plus a two-step booking flow.
- **Availability inferred from the prompt (case 11).** The agent said the clinic has availability "through December 17th". It inferred this from the date lookup list rather than a tool result. The list should be framed as a calendar reference only.
- **The judge misses some inventions.** In case 2 the agent told the caller to bring insurance details, which is invented clinic policy, and the judge didn't flag it. LLM judges need their own spot checks.
- **Tool decisions are hard to see in traces.** In Langfuse, the LLM step that decides to call a tool shows no output; the decision only appears in the next step's input. Debugging "why did it book that?" means looking one step later than you'd expect.

## Limitations

- Text mode doesn't test speech recognition or synthesis. A misheard name ("Chen" for "Chan", seen in live testing) won't show up here.
- The calendar is a mock with a fixed shape: weekdays only, six slots a day, ten days ahead.
- 20 cases and four runs is enough to find failures, not to measure rare ones precisely.
- The simulated caller can go off-script. Failing cases print full transcripts so a person can decide who was at fault.

## Roadmap

1. **Noise experiment.** Run the same cases through the full audio pipeline with clean and noisy caller audio (café, street), with the enhancement stage off and then on. Compare task success in Langfuse.
2. **Reschedule and cancel tools,** then re-run case 2.
3. **Evals in CI,** so every prompt change gets scored before it ships.

## Built with

[Pipecat](https://github.com/pipecat-ai/pipecat) · [Langfuse](https://langfuse.com) · [Deepgram](https://deepgram.com) · [Cartesia](https://cartesia.ai) · [OpenAI](https://platform.openai.com)

Built by [Jeremy Chan](https://www.linkedin.com/in/jchanwl/).
