import asyncio

from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineTask

from pipecat.transports.local.audio import LocalAudioTransport, LocalAudioTransportParams
from src.frame_bridge import InputToOutputAudioBridge

async def main():
    params = LocalAudioTransportParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
        input_device_index=0,     # MacBook Air Microphone
        output_device_index=1,    # MacBook Air Speakers
        audio_in_sample_rate=48000,
        audio_out_sample_rate=48000,
        audio_in_channels=1,
        audio_out_channels=2,
        audio_in_stream_on_start=True,
        audio_in_passthrough=True,
        audio_out_10ms_chunks=2,
    )

    transport = LocalAudioTransport(params)
    bridge = InputToOutputAudioBridge()

    pipeline = Pipeline([
        transport.input(),
        bridge,              # <-- crucial: converts input frames to output frames
        transport.output(),
    ])

    task = PipelineTask(pipeline)
    runner = PipelineRunner()
    await runner.run(task)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nStopped.")
