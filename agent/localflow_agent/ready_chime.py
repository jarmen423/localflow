"""Pleasant, zero-dependency synthesized ready chime for LocalFlow startup.

Synthesizes a warm, crystalline celesta/glass-bell ready chime (`E5 -> B5`
perfect fifth) using Python stdlib (`math`, `array`, `wave`) so desktop startup
pays zero NumPy/PortAudio import latency.

On Windows, plays from an in-memory WAV buffer via `winsound.PlaySound`
(instant, zero audio-device conflict with `sounddevice` mic streams). On
macOS/Linux, falls back to `sounddevice` playback.
"""

from __future__ import annotations

import array
import io
import math
import sys
import threading
import wave
from typing import Callable, Optional

from .config import log_debug

SAMPLE_RATE = 44100


def _synthesize_pcm16_stereo(volume: float = 0.20, sample_rate: int = SAMPLE_RATE) -> array.array:
    """Synthesize stereo int16 PCM samples for the warm two-note ready chime."""
    vol = float(max(0.0, min(1.0, volume)))
    duration_s = 0.72
    n = int(sample_rate * duration_s)
    two_pi = 2.0 * math.pi
    inv_sr = 1.0 / sample_rate

    f1 = 659.25   # E5 soft grace bloom
    f2 = 987.77   # B5 warm bell ding
    f3 = 1975.53  # B6 delicate crystalline shimmer
    t2_start = 0.070

    # Precompute sample-step constants for crisp pure-Python speed (~15ms)
    mono = [0.0] * n
    fade_start = max(0, n - int(sample_rate * 0.04))
    fade_len = max(1, n - fade_start)
    peak = 1e-9

    for i in range(n):
        t = i * inv_sr
        val = 0.0

        # Note 1: soft E5 grace bloom
        atk1 = 1.0 if t >= 0.005 else (0.5 - 0.5 * math.cos(math.pi * (t / 0.005)))
        e1 = math.exp(-t / 0.15)
        e1_2 = math.exp(-t / 0.072)
        val += 0.44 * atk1 * (
            math.sin(two_pi * f1 * t) * e1
            + 0.24 * math.sin(two_pi * (f1 * 2.0) * t) * e1_2
        )

        # Note 2: crystalline B5 ready ding
        if t >= t2_start:
            dt = t - t2_start
            atk2 = 1.0 if dt >= 0.005 else (0.5 - 0.5 * math.cos(math.pi * (dt / 0.005)))
            e2 = math.exp(-dt / 0.23)
            e2_2 = math.exp(-dt / 0.11)
            e2_3 = math.exp(-dt / 0.055)
            val += 0.78 * atk2 * (
                math.sin(two_pi * f2 * dt) * e2
                + 0.26 * math.sin(two_pi * (f2 * 2.0) * dt) * e2_2
                + 0.08 * math.sin(two_pi * (f2 * 3.004) * dt) * e2_3
            )
            val += 0.10 * atk2 * math.sin(two_pi * f3 * dt) * e2_2

        if i >= fade_start:
            val *= (n - i) / fade_len

        mono[i] = val
        av = abs(val)
        if av > peak:
            peak = av

    scale = (vol / peak) * 32767.0
    shift = max(1, int(sample_rate * 0.00035))
    pcm = array.array("h", [0]) * (n * 2)
    for i in range(n):
        l_s = int(max(-32767, min(32767, mono[i] * scale)))
        r_src = mono[i - shift] if i >= shift else 0.0
        r_s = int(max(-32767, min(32767, r_src * scale)))
        idx = i * 2
        pcm[idx] = l_s
        pcm[idx + 1] = r_s
    return pcm


def synthesize_ready_chime_wav_bytes(volume: float = 0.20, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Return an in-memory 16-bit stereo WAV containing the ready chime (pure stdlib)."""
    pcm = _synthesize_pcm16_stereo(volume=volume, sample_rate=sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def synthesize_ready_chime(volume: float = 0.20, sample_rate: int = SAMPLE_RATE):
    """Return stereo float32 NumPy array of the ready chime (for sounddevice/tests)."""
    import numpy as np

    pcm = _synthesize_pcm16_stereo(volume=volume, sample_rate=sample_rate)
    arr = np.frombuffer(pcm, dtype=np.int16).reshape(-1, 2).astype(np.float32) / 32767.0
    return arr


def play_ready_chime_async(
    *,
    delay_s: float = 0.30,
    volume: float = 0.20,
    should_cancel: Optional[Callable[[], bool]] = None,
) -> threading.Thread:
    """Play the ready chime on a daemon thread after `delay_s` (synced to phosphor bloom)."""

    def _worker() -> None:
        try:
            # Synthesize during the wait window so playback starts right on the beat.
            t0 = threading.Event()
            wav_bytes = synthesize_ready_chime_wav_bytes(volume=volume) if sys.platform == "win32" else None
            if delay_s > 0:
                t0.wait(delay_s)
            if should_cancel is not None and should_cancel():
                return

            if sys.platform == "win32" and wav_bytes is not None:
                import winsound

                winsound.PlaySound(wav_bytes, winsound.SND_MEMORY)
                return

            import sounddevice as sd

            audio = synthesize_ready_chime(volume=volume)
            sd.play(audio, samplerate=SAMPLE_RATE, blocking=True)
        except Exception as exc:
            log_debug(f"Ready chime skipped: {exc}")

    t = threading.Thread(target=_worker, name="localflow-ready-chime", daemon=True)
    t.start()
    return t
