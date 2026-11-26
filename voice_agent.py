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
        ))
    raise NotImplementedError("file input comes in Step 3")


SYSTEM = (
    "You are the receptionist for a dental clinic in Berlin. "
    "Help callers book, move or cancel appointments. "
    "Keep replies to one or two short sentences. "
    "Your output is spoken aloud: no lists, markdown or emoji."
)


async def main():
    transport = make_transport()

    stt = DeepgramSTTService(api_key=os.getenv("DEEPGRAM_API_KEY"))
    llm = OpenAILLMService(api_key=os.getenv(
        "OPENAI_API_KEY"), model="gpt-4o-mini")
    tts = CartesiaTTSService(api_key=os.getenv("CARTESIA_API_KEY"),
                             voice_id=os.getenv("CARTESIA_VOICE_ID"))

    context = LLMContext([{"role": "system", "content": SYSTEM}])
    user_agg, assistant_agg = LLMContextAggregatorPair(context)

    enhancer = EnhancerPassthrough()

    pipeline = Pipeline([
        transport.input(),
        enhancer,          # your passthrough / ai-coustics stage
        stt,
        user_agg,
        llm,
        tts,
        transport.output(),
        assistant_agg,
    ])

    task = PipelineTask(pipeline, params=PipelineParams(
        allow_interruptions=True,
        enable_metrics=True,   # you'll want this for Langfuse in Step 3
    ))
    await PipelineRunner().run(task)

if __name__ == "__main__":
    asyncio.run(main())
