"""Pleasant, lightweight synthesized ready chime for LocalFlow startup.

Synthesizes a warm, crystalline celesta/glass-bell ready chime purely in NumPy
and plays it asynchronously through `sounddevice` (both already core LocalFlow
dependencies — zero external audio files or OS beep harshness).
"""

from __future__ import annotations

import threading
from typing import Callable, Optional

import numpy as np

from .config import log_debug

SAMPLE_RATE = 44100


def synthesize_ready_chime(volume: float = 0.20, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Generate a gentle, studio-grade crystalline two-note ready chime (stereo float32).

    Musical voicing: soft grace bloom on E5 (659.25 Hz) lifting into a warm,
    bell-like B5 (987.77 Hz) perfect-fifth ding with delicate upper shimmer
    and smooth raised-cosine attacks (zero clicks).
    """
    vol = float(max(0.0, min(1.0, volume)))
    duration_s = 0.78
    n = int(sample_rate * duration_s)
    t = np.linspace(0.0, duration_s, n, endpoint=False, dtype=np.float64)

    def _bell_tone(start_s: float, freq: float, amp: float, decay_s: float) -> np.ndarray:
        dt = np.maximum(t - start_s, 0.0)
        active = (t >= start_s).astype(np.float64)
        # 5ms raised-cosine attack prevents any speaker click
        attack = np.minimum(dt / 0.005, 1.0)
        attack = 0.5 - 0.5 * np.cos(np.pi * attack)
        # Fundamental + gentle 2nd harmonic + faint glassy 3rd harmonic (decays faster)
        env1 = np.exp(-dt / decay_s)
        env2 = np.exp(-dt / (decay_s * 0.48))
        env3 = np.exp(-dt / (decay_s * 0.24))
        wave = (
            1.00 * np.sin(2.0 * np.pi * freq * dt) * env1
            + 0.26 * np.sin(2.0 * np.pi * (freq * 2.0) * dt) * env2
            + 0.08 * np.sin(2.0 * np.pi * (freq * 3.004) * dt) * env3
        )
        return active * attack * wave * amp

    # Gentle lifting fifth: soft E5 grace bloom -> crystalline B5 ready ding
    mono = (
        _bell_tone(0.00, 659.25, 0.44, 0.16)
        + _bell_tone(0.075, 987.77, 0.78, 0.24)
        + _bell_tone(0.075, 1975.53, 0.10, 0.11)
    )

    # Smooth tail fade-out over the last 40ms
    fade_samples = min(int(sample_rate * 0.04), n)
    if fade_samples > 0:
        mono[-fade_samples:] *= np.linspace(1.0, 0.0, fade_samples, dtype=np.float64)

    peak = float(np.max(np.abs(mono))) or 1.0
    mono = (mono / peak) * vol

    # Subtle stereo width (0.35ms Haas micro-shift feels airy on headphones/speakers)
    shift = max(1, int(sample_rate * 0.00035))
    right = np.roll(mono, shift)
    right[:shift] = 0.0
    stereo = np.stack([mono, right], axis=1).astype(np.float32)
    return stereo


def play_ready_chime_async(
    *,
    delay_s: float = 0.52,
    volume: float = 0.20,
    should_cancel: Optional[Callable[[], bool]] = None,
) -> threading.Thread:
    """Play the ready chime on a daemon thread after `delay_s` (synced to phosphor bloom)."""
    def _worker() -> None:
        try:
            if delay_s > 0:
                if threading.Event().wait(delay_s):
                    return
            if should_cancel is not None and should_cancel():
                return
            import sounddevice as sd

            audio = synthesize_ready_chime(volume=volume)
            sd.play(audio, samplerate=SAMPLE_RATE, blocking=True)
        except Exception as exc:
            log_debug(f"Ready chime skipped: {exc}")

    t = threading.Thread(target=_worker, name="localflow-ready-chime", daemon=True)
    t.start()
    return t
