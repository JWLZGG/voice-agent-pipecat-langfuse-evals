import base64
from pipecat.utils.tracing.setup import setup_tracing
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
import mock_calendar
from pipecat.services.llm_service import FunctionCallParams
from pipecat.adapters.schemas.tools_schema import ToolsSchema
from pipecat.adapters.schemas.function_schema import FunctionSchema
from datetime import date, timedelta
from pipecat.processors.frame_processor import FrameProcessor, FrameDirection
import asyncio
import os
from dotenv import load_dotenv
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineTask, PipelineParams
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.services.deepgram.stt import DeepgramSTTService
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.services.cartesia.tts import CartesiaTTSService
from pipecat.transports.local.audio import LocalAudioTransport, LocalAudioTransportParams

load_dotenv()


if os.getenv("ENABLE_TRACING") == "true":
    auth = base64.b64encode(
        f"{os.getenv('LANGFUSE_PUBLIC_KEY')}:{os.getenv('LANGFUSE_SECRET_KEY')}".encode()
    ).decode()
    exporter = OTLPSpanExporter(
        endpoint=f"{os.getenv('LANGFUSE_HOST')}/api/public/otel/v1/traces",
        headers={
            "Authorization": f"Basic {auth}",
            "x-langfuse-ingestion-version": "4",
        },
    )
    setup_tracing(service_name="voice-booking-agent",
                  exporter=exporter, console_export=False)


check_availability_schema = FunctionSchema(
    name="check_availability",
    description="List free appointment times on a given day.",
    properties={
        "day": {"type": "string", "description": "Date in YYYY-MM-DD format"}
    },
    required=["day"],
)

book_appointment_schema = FunctionSchema(
    name="book_appointment",
    description="Book a free slot. Only call after the caller confirmed day, time and name.",
    properties={
        "day": {"type": "string", "description": "YYYY-MM-DD"},
        "time": {"type": "string", "description": "HH:MM, 24-hour"},
        "name": {"type": "string", "description": "Caller's full name"},
    },
    required=["day", "time", "name"],
)

tools = ToolsSchema(
    standard_tools=[check_availability_schema, book_appointment_schema]
)


async def handle_check_availability(params: FunctionCallParams):
    day = params.arguments["day"]
    await params.result_callback(
        {"day": day, "free_times": mock_calendar.check_availability(day)}
    )


async def handle_book_appointment(params: FunctionCallParams):
    arguments = params.arguments
    await params.result_callback(
        mock_calendar.book_appointment(
            arguments["day"], arguments["time"], arguments["name"]
        )
    )


class EnhancerPassthrough(FrameProcessor):
    """Placeholder for audio enhancement (e.g. ai-coustics). Passes audio through unchanged for now."""

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        await self.push_frame(frame, direction)


def make_transport(mode="mic"):
    if mode == "mic":
        return LocalAudioTransport(LocalAudioTransportParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            vad_analyzer=SileroVADAnalyzer(),
        ))
    raise NotImplementedError("file input comes in Step 3")


TODAY = date.today().strftime("%A, %d %B %Y")
UPCOMING = "; ".join(
    (date.today() + timedelta(days=i)).strftime("%A %d %B = %Y-%m-%d")
    for i in range(1, 15)
)

SYSTEM = (
    f"You are the receptionist for a dental clinic in Berlin. Today is {TODAY}. "
    "Help callers book appointments. "
    "Always call check_availability before offering times; never invent availability. "
    "Before booking, confirm the day, time and the caller's name. "
    "Never say an appointment is booked unless book_appointment returned success. "
    "Keep replies to one or two short sentences. "
    "Your output is spoken aloud: no lists, markdown or emoji; say times naturally, like 'two pm'."
    f" Upcoming dates: {UPCOMING}. Use this list to resolve phrases like 'next Tuesday'; never calculate dates yourself."
)


async def main():
    transport = make_transport()

    stt = DeepgramSTTService(api_key=os.getenv("DEEPGRAM_API_KEY"))
    llm = OpenAILLMService(
        api_key=os.getenv("OPENAI_API_KEY"),
        model="gpt-4o-mini",
    )
    tts = CartesiaTTSService(
        api_key=os.getenv("CARTESIA_API_KEY"),
        voice_id=os.getenv("CARTESIA_VOICE_ID"),
    )

    llm.register_function("check_availability", handle_check_availability)
    llm.register_function("book_appointment", handle_book_appointment)

    context = LLMContext([{"role": "system", "content": SYSTEM}], tools=tools)
    user_agg, assistant_agg = LLMContextAggregatorPair(context)

    enhancer = EnhancerPassthrough()

    pipeline = Pipeline([
        transport.input(),
        enhancer,
        stt,
        user_agg,
        llm,
        tts,
        transport.output(),
        assistant_agg,
    ])

    task = PipelineTask(
        pipeline,
        params=PipelineParams(
            allow_interruptions=True,
            enable_metrics=True,
        ),
        enable_tracing=True,
        conversation_id="live-test",
    )
    await PipelineRunner().run(task)


if __name__ == "__main__":
    asyncio.run(main())
