import inspect
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.frames.frames import InputAudioRawFrame, OutputAudioRawFrame

class InputToOutputAudioBridge(FrameProcessor):
    """
    Converts InputAudioRawFrame -> OutputAudioRawFrame so LocalAudioOutputTransport
    can play mic audio to speakers.
    """

    def __init__(self):
        super().__init__()
        self._out_sig = inspect.signature(OutputAudioRawFrame)

    async def process_frame(self, frame, direction):
        # Always forward non-audio frames unchanged
        if not isinstance(frame, InputAudioRawFrame):
            await self.push_frame(frame, direction)
            return

        # Extract common fields from InputAudioRawFrame (names can vary by version)
        audio = getattr(frame, "audio", None)
        if audio is None:
            audio = getattr(frame, "data", None)
        if audio is None:
            # Can't translate; forward as-is
            await self.push_frame(frame, direction)
            return

        sample_rate = getattr(frame, "sample_rate", None)
        channels = getattr(frame, "channels", None)
        if channels is None:
            channels = getattr(frame, "num_channels", None)

        # Build OutputAudioRawFrame with whatever args this version expects
        kwargs = {}
        for name, param in self._out_sig.parameters.items():
            if name == "self":
                continue
            if name in ("audio", "data", "pcm", "buffer"):
                kwargs[name] = audio
            elif name in ("sample_rate", "sr") and sample_rate is not None:
                kwargs[name] = sample_rate
            elif name in ("channels", "num_channels") and channels is not None:
                kwargs[name] = channels

        out = OutputAudioRawFrame(**kwargs)
        await self.push_frame(out, direction)
