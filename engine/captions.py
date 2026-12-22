"""Build the title overlay or offline word-timed subtitles."""

import sys
import json
from pathlib import Path
from title import label
import models
import subprocess as sp


if len(sys.argv) == 1:
    label(sys.stdin.read(), Path("title.png"))
else:
    models.require("whisper")
    from faster_whisper import WhisperModel

    path, dest = sys.argv[1:3]
    wav = Path(dest).with_suffix(".wav")
    sp.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            path,
            "-ac",
            "1",
            "-ar",
            "16000",
            wav,
        ],
        check=True,
    )
    model = WhisperModel(
        str(models.location("whisper")),
        device="cpu",
        compute_type="int8",
        cpu_threads=4,
        local_files_only=True,
    )
    parts, _ = model.transcribe(
        str(wav), word_timestamps=True, vad_filter=True, beam_size=2
    )
    words = [
        dict(word=w.word.strip(), start=w.start, end=w.end)
        # Whisper's own silence rule: drop a segment only when it looks like
        # silence and the text is also unsure. Game audio under the voice
        # often pushes no_speech_prob past 0.6 on clearly spoken lines.
        for part in parts
        if part.no_speech_prob < 0.6 or part.avg_logprob > -1.0
        for w in part.words if w.word.strip()
    ]
    Path(dest).write_text(json.dumps(words, ensure_ascii=False))
