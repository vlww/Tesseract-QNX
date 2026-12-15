#!/usr/bin/env python3
"""Word timestamps for the narration clips (v1..v9), used to time the video's graphics.

    scripts/align.py DIR > words.txt
"""
import subprocess
import sys

import numpy as np

from faster_whisper import WhisperModel

d = sys.argv[1]
m = WhisperModel("small.en", device="cpu", compute_type="int8", cpu_threads=4)
for i in range(1, 10):
    pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", f"{d}/v{i}.m4a", "-f", "s16le", "-ac", "1",
                          "-ar", "16000", "-"], capture_output=True, check=True).stdout
    audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    segs, _ = m.transcribe(audio, word_timestamps=True, beam_size=5)
    words = [w for s in segs for w in s.words]
    print(f"## {i}")
    print(" ".join(f"{w.word.strip()}|{w.start:.2f}" for w in words), flush=True)
