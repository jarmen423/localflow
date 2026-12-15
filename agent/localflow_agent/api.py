"""
API communication layer for the LocalFlow Desktop Agent.

Purpose & Reasoning:
    This module encapsulates all HTTP requests to the hosted LocalFlow API
    (transcription, refinement, agent query) and the shared audio-processing
    pipeline (``process_audio_bytes``). By isolating network I/O here, the
    agent orchestrator (``__init__.py``) and recovery module (``recovery.py``)
    can both call the same pipeline without duplicating logic.

Dependencies:
    - .config: CONFIG, CLIENT_VERSION, log_* helpers.
    - requests: HTTP client with multipart and JSON support.
    - base64: Encoding fallback for legacy JSON upload path.

Role in Codebase:
    Imported by recovery.py (for ``process_audio_bytes``) and __init__.py
    (for ``run()``). Depends only on config.py.

Key Technologies/APIs:
    - requests.post: HTTP upload with multipart/form-data and JSON bodies.
    - base64.b64encode: Fallback encoding for servers that don't support multipart.
"""

import base64
import io
import wave
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import requests

from .config import CONFIG, CLIENT_VERSION, log_info, log_error, log_warning


def _get_transcribe_endpoint() -> str:
    """Return the transcribe API URL."""
    return f"{CONFIG.api_url.rstrip('/')}/api/dictation/transcribe"


def _get_refine_endpoint() -> str:
    """Return the refine API URL."""
    return f"{CONFIG.api_url.rstrip('/')}/api/dictation/refine"


# ---------------------------------------------------------------------------
# Transcription helpers
# ---------------------------------------------------------------------------

def _transcribe_multipart(audio_bytes: bytes, translate: bool, api_key: str, processing_mode: str) -> dict:
    """Send raw WAV bytes as multipart/form-data.

    Returns the parsed JSON response dict on success.
    Raises HTTPError on non-2xx responses (caller falls back to JSON).
    """
    response = requests.post(
        _get_transcribe_endpoint(),
        files={"audio": ("audio.wav", audio_bytes, "audio/wav")},
        data={
            "mode": processing_mode,
            "translate": str(translate).lower(),
            "apiKey": api_key,
        },
        timeout=60,
        headers={"X-Client-Version": CLIENT_VERSION},
    )
    response.raise_for_status()
    return response.json()


def _transcribe_json(audio_bytes: bytes, translate: bool, api_key: str, processing_mode: str) -> dict:
    """Send base64-encoded audio as JSON (legacy fallback for old servers).

    Returns the parsed JSON response dict on success.
    """
    audio_base64 = base64.b64encode(audio_bytes).decode("utf-8")
    response = requests.post(
        _get_transcribe_endpoint(),
        json={
            "audio": audio_base64,
            "mode": processing_mode,
            "translate": translate,
            "apiKey": api_key,
        },
        timeout=60,
        headers={
            "Content-Type": "application/json",
            "X-Client-Version": CLIENT_VERSION,
        },
    )
    response.raise_for_status()
    return response.json()


class _PayloadTooLarge(Exception):
    """Raised when the server rejects a single upload with HTTP 413."""


def _is_413(e: requests.exceptions.HTTPError) -> bool:
    return e.response is not None and e.response.status_code == 413


def _transcribe_single(audio_bytes: bytes, translate: bool, api_key: str, processing_mode: str) -> dict:
    """Upload one WAV blob (multipart first, base64 JSON fallback).

    Raises ``_PayloadTooLarge`` on a 413 so the caller can split the audio
    further instead of failing the whole dictation. (The JSON fallback is
    skipped for 413s: base64 is ~33% larger, so it can never fit.)
    """
    try:
        return _transcribe_multipart(audio_bytes, translate, api_key, processing_mode)
    except requests.exceptions.Timeout:
        log_error("Transcription request timed out (60s)")
        return {"success": False, "error": "Transcription timed out"}
    except requests.exceptions.ConnectionError as e:
        log_error(f"Failed to connect to transcription API: {e}")
        return {"success": False, "error": f"Connection failed: {e}"}
    except requests.exceptions.HTTPError as e:
        if _is_413(e):
            raise _PayloadTooLarge() from e
        status = e.response.status_code if e.response is not None else "?"
        log_warning(f"Multipart upload failed ({status}), falling back to JSON")
    except Exception as e:
        log_error(f"Transcription request failed: {e}")
        return {"success": False, "error": str(e)}

    try:
        return _transcribe_json(audio_bytes, translate, api_key, processing_mode)
    except requests.exceptions.HTTPError as e:
        if _is_413(e):
            raise _PayloadTooLarge() from e
        log_error(f"Transcription request failed: {e}")
        return {"success": False, "error": str(e)}
    except Exception as e:
        log_error(f"Transcription request failed: {e}")
        return {"success": False, "error": str(e)}


# ---------------------------------------------------------------------------
# Long-audio chunking
# ---------------------------------------------------------------------------

# The hosted API sits behind Vercel's 4.5 MB request-body limit. 16 kHz mono
# int16 PCM is 32 KB/s, so ~140 s fits in one request; stay well under that.
MAX_CHUNK_SECONDS = 90.0
# Search this far before each nominal cut point for the quietest spot so we
# don't slice through the middle of a word.
SPLIT_SEARCH_SECONDS = 8.0
# Don't keep halving below this length after repeated 413s.
MIN_CHUNK_SECONDS = 10.0
MAX_PARALLEL_CHUNKS = 3


def _read_wav(audio_bytes: bytes):
    """Return (params, int16 samples shaped [frames, channels])."""
    with wave.open(io.BytesIO(audio_bytes), "rb") as w:
        params = w.getparams()
        frames = w.readframes(params.nframes)
    if params.sampwidth != 2:
        raise ValueError(f"Unsupported WAV sample width: {params.sampwidth}")
    samples = np.frombuffer(frames, dtype="<i2").reshape(-1, params.nchannels)
    return params, samples


def _write_wav(params, samples: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(params.nchannels)
        w.setsampwidth(params.sampwidth)
        w.setframerate(params.framerate)
        w.writeframes(np.ascontiguousarray(samples, dtype="<i2").tobytes())
    return buf.getvalue()


def _quietest_frame(samples: np.ndarray, lo: int, hi: int, rate: int) -> int:
    """Centre index of the lowest-energy ~50 ms window within samples[lo:hi]."""
    win = max(1, int(rate * 0.05))
    seg = samples[lo:hi].astype(np.float32).mean(axis=1)
    if len(seg) <= win:
        return (lo + hi) // 2
    energy = np.convolve(seg * seg, np.ones(win, dtype=np.float32), mode="valid")
    return lo + int(np.argmin(energy)) + win // 2


def _split_wav(audio_bytes: bytes, max_seconds: float) -> list:
    """Split WAV bytes into WAV chunks of at most ``max_seconds`` each,
    cutting at the quietest moment in the final ``SPLIT_SEARCH_SECONDS``
    before each limit."""
    params, samples = _read_wav(audio_bytes)
    rate = params.framerate
    total = len(samples)
    max_len = int(max_seconds * rate)
    search = min(int(SPLIT_SEARCH_SECONDS * rate), max_len // 4)

    bounds = [0]
    while total - bounds[-1] > max_len:
        start = bounds[-1]
        bounds.append(_quietest_frame(samples, start + max_len - search, start + max_len, rate))
    bounds.append(total)
    return [_write_wav(params, samples[a:b]) for a, b in zip(bounds, bounds[1:]) if b > a]


def _wav_duration(audio_bytes: bytes) -> float:
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:
        return 0.0


def _merge_results(results: list) -> dict:
    """Combine ordered per-chunk transcription results into one result."""
    failed = [r for r in results if not r.get("success")]
    if failed:
        err = failed[0].get("error") or failed[0].get("details") or "Transcription failed"
        if len(results) > 1:
            err = f"{len(failed)}/{len(results)} chunk(s) failed: {err}"
        return {"success": False, "error": err}
    text = " ".join(t for t in ((r.get("text") or "").strip() for r in results) if t)
    merged = dict(results[0])
    merged.update({
        "success": True,
        "text": text,
        "wordCount": len(text.split()),
        "processingTime": sum(r.get("processingTime", 0) or 0 for r in results),
        "chunks": len(results),
    })
    return merged


def _transcribe_adaptive(audio_bytes: bytes, translate: bool, api_key: str, processing_mode: str) -> dict:
    """Transcribe one chunk; if the server says 413, halve it and retry."""
    try:
        return _transcribe_single(audio_bytes, translate, api_key, processing_mode)
    except _PayloadTooLarge:
        duration = _wav_duration(audio_bytes)
        if duration < MIN_CHUNK_SECONDS * 2:
            log_error(f"Server rejected a {duration:.0f}s chunk as too large (413)")
            return {"success": False, "error": "Audio chunk too large for server (413)"}
        log_warning(f"{duration:.0f}s chunk rejected (413); splitting in half")
        parts = _split_wav(audio_bytes, duration / 2 + SPLIT_SEARCH_SECONDS / 2)
        return _merge_results([
            _transcribe_adaptive(p, translate, api_key, processing_mode) for p in parts
        ])


def _transcribe_audio(audio_bytes: bytes, translate: bool, api_key: str, processing_mode: str) -> dict:
    """Send audio to the transcription API and return the result.

    POSTs raw WAV bytes as multipart/form-data to the hosted transcribe
    endpoint (base64 JSON fallback for older servers).

    Recordings of any length are supported: audio longer than
    ``MAX_CHUNK_SECONDS`` is split at quiet points, the chunks are
    transcribed in parallel, and the text is joined back in order. If the
    server still answers 413 for a chunk, that chunk is halved recursively.
    This keeps every request under Vercel's 4.5 MB body limit.

    Args:
        audio_bytes: Raw WAV audio data (16kHz mono int16 PCM).
        translate: Whether to translate non-English audio to English.
        api_key: User's Groq API key.
        processing_mode: Where processing occurs.

    Returns:
        dict: API response with keys success, text, wordCount, mode, processingTime.
    """
    duration = _wav_duration(audio_bytes)
    if duration <= MAX_CHUNK_SECONDS:
        return _transcribe_adaptive(audio_bytes, translate, api_key, processing_mode)

    try:
        chunks = _split_wav(audio_bytes, MAX_CHUNK_SECONDS)
    except Exception as e:
        log_warning(f"Could not split long recording ({e}); sending as one upload")
        return _transcribe_adaptive(audio_bytes, translate, api_key, processing_mode)

    log_info(f"Long recording ({duration:.0f}s): transcribing in {len(chunks)} chunks")
    with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_CHUNKS, len(chunks))) as pool:
        results = list(pool.map(
            lambda c: _transcribe_adaptive(c, translate, api_key, processing_mode), chunks
        ))
    return _merge_results(results)


# ---------------------------------------------------------------------------
# Refinement helpers
# ---------------------------------------------------------------------------

# Each refine request carries at most this much text. Keeps both the
# server's 10k-char input cap and the LLM's output-token budget comfortably
# satisfied however long the dictation is.
MAX_REFINE_CHARS = 3000
REFINE_PROVIDERS = ("groq", "cerebras", "ollama")


def _split_text(text: str, max_chars: int = MAX_REFINE_CHARS) -> list:
    """Split text into pieces of <= max_chars, preferring paragraph, then
    sentence, then word boundaries."""
    import re

    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else []

    units = []
    for para in re.split(r"\n\s*\n", text):
        units.extend(s for s in re.split(r"(?<=[.!?])\s+", para.strip()) if s)
        units.append("\n\n")
    units = units[:-1]

    pieces, current = [], ""
    for unit in units:
        if unit == "\n\n":
            if current:
                current += "\n\n"
            continue
        while len(unit) > max_chars:  # a single very long "sentence"
            cut = unit.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            if current.strip():
                pieces.append(current.strip())
                current = ""
            pieces.append(unit[:cut].strip())
            unit = unit[cut:].strip()
        candidate = f"{current} {unit}" if current and not current.endswith("\n\n") else current + unit
        if len(candidate) > max_chars and current.strip():
            pieces.append(current.strip())
            current = unit
        else:
            current = candidate
    if current.strip():
        pieces.append(current.strip())
    return pieces


def _refine_settings() -> tuple:
    """Return (provider, cerebras_key), honouring env > config.json > default."""
    from .config import _load_config_file, _string_setting

    cfg = _load_config_file()
    provider = _string_setting(cfg, "refine_provider", "LOCALFLOW_REFINE_PROVIDER", CONFIG.refine_provider).strip().lower()
    if provider not in REFINE_PROVIDERS:
        log_warning(f"Unknown refine provider {provider!r}; using groq (choices: {', '.join(REFINE_PROVIDERS)})")
        provider = "groq"
    cerebras_key = CONFIG.cerebras_api_key or str(cfg.get("cerebras_api_key", "") or "")
    return provider, cerebras_key


def _refine_one(text: str, mode: str, processing_mode: str, translate: bool, api_key: str) -> dict:
    """POST a single (<= MAX_REFINE_CHARS) piece of text to /refine."""
    provider, cerebras_key = _refine_settings()
    payload = {
        "text": text,
        "mode": mode,
        "processingMode": processing_mode,
        "translated": translate,
        # BYOK: refine with the user's own keys, never the server operator's.
        "apiKey": api_key,
    }
    if cerebras_key:
        payload["cerebrasApiKey"] = cerebras_key
    # Outline (Alt+M) keeps its dedicated Cerebras routing; everything else
    # uses the configured provider.
    if mode != "outline":
        payload["refineProvider"] = provider

    try:
        response = requests.post(
            _get_refine_endpoint(),
            json=payload,
            timeout=45,
            headers={"Content-Type": "application/json", "X-Client-Version": CLIENT_VERSION},
        )
    except requests.exceptions.Timeout:
        log_error("Refinement request timed out (45s)")
        return {"success": False, "error": "Refinement timed out"}
    except Exception as e:
        log_error(f"Refinement request failed: {e}")
        return {"success": False, "error": str(e)}

    try:
        body = response.json()
    except ValueError:
        body = {}
    if not response.ok or not body.get("success"):
        error = body.get("details") or body.get("error") or f"HTTP {response.status_code}"
        log_error(f"Refinement failed ({provider if mode != 'outline' else 'outline'}): {error}")
        return {"success": False, "error": error}
    return body


def _refine_text(text: str, mode: str, processing_mode: str, translate: bool = False, api_key: str = "") -> dict:
    """Refine text via the API, splitting long transcripts into pieces.

    Args:
        text: The raw transcribed text to refine.
        mode: The refinement mode (developer, concise, professional, outline, cleanup).
        processing_mode: Where processing occurs.
        translate: Whether the text was translated.
        api_key: User's Groq API key (BYOK).

    Returns:
        dict: API response with keys success, refinedText, etc.
    """
    pieces = _split_text(text)
    if len(pieces) <= 1:
        return _refine_one(text, mode, processing_mode, translate, api_key)

    log_info(f"Long transcript ({len(text)} chars): refining in {len(pieces)} pieces")
    with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_CHUNKS, len(pieces))) as pool:
        results = list(pool.map(
            lambda p: _refine_one(p, mode, processing_mode, translate, api_key), pieces
        ))
    failed = [r for r in results if not r.get("success")]
    if failed:
        return {"success": False, "error": f"{len(failed)}/{len(results)} piece(s) failed: {failed[0].get('error')}"}
    joiner = "\n\n" if mode == "outline" else " "
    merged = dict(results[0])
    merged["refinedText"] = joiner.join(r.get("refinedText", "").strip() for r in results)
    return merged


def _agent_query(text: str, ghost: bool = False) -> dict:
    """Send text to the voice agent and return the answer.

    When VoiceUse is installed locally, runs the command through the
    VoiceUse Brain pipeline (LLM → tool calls → OS control). When not
    installed, falls back to the hosted API endpoint.

    Args:
        text: The transcribed question/command text.

    Returns:
        dict: Response with keys success, answer, etc.
    """
    # Try local VoiceUse Brain first
    try:
        from localflow_agent.agent_bridge import is_available, run_agent

        if is_available():
            log_info("Running voice command via VoiceUse Brain...")
            result = run_agent(text, ghost=ghost)
            if result.get("success"):
                return {
                    "success": True,
                    "answer": result.get("message", ""),
                }
            else:
                error = result.get("message") or "Agent execution failed"
                log_error(f"VoiceUse Brain failed: {error}")
                return {"success": False, "error": error}
    except ImportError:
        pass  # agent_bridge not available, fall through to hosted API
    except Exception as e:
        log_warning(f"Local agent bridge error, falling back to hosted API: {e}")

    # Fallback: hosted API
    try:
        endpoint = f"{CONFIG.api_url.rstrip('/')}/api/agent/query"
        response = requests.post(
            endpoint,
            json={"text": text},
            timeout=45,
            headers={"Content-Type": "application/json"},
        )
        # Special-case the HOSTED_AGENT_NOT_CONFIGURED 503 so the user
        # sees an actionable error instead of a generic 500. The
        # workaround is: install voiceuse locally via
        # `localflow-agent --setup` so the local Brain handles the query.
        if response.status_code == 503:
            try:
                body = response.json()
            except Exception:
                body = {}
            if body.get("code") == "HOSTED_AGENT_NOT_CONFIGURED":
                msg = body.get("error", "Hosted agent endpoint not configured")
                log_error(
                    "Voice agent is unavailable: hosted endpoint is not configured. "
                    "Run `localflow-agent --setup` to install the local voiceuse "
                    "fallback (uses your BYOK Groq key directly, no server required)."
                )
                return {"success": False, "error": msg}
        response.raise_for_status()
        return response.json()
    except requests.exceptions.Timeout:
        log_error("Agent query timed out (45s)")
        return {"success": False, "error": "Agent query timed out"}
    except Exception as e:
        log_error(f"Agent query failed: {e}")
        return {"success": False, "error": str(e)}


def _format_text(text: str, format_target: str, processing_mode: str) -> str:
    """Send text to the formatting API and return the formatted result."""
    payload = {
        "text": text,
        "operation": "text_format",
        "formatTarget": format_target,
        "processingMode": processing_mode,
    }
    _, cerebras_key = _refine_settings()
    if cerebras_key:
        payload["cerebrasApiKey"] = cerebras_key
    response = requests.post(_get_refine_endpoint(), json=payload, timeout=45)
    payload = response.json()
    if not response.ok or not payload.get("success"):
        raise RuntimeError(payload.get("details") or payload.get("error") or "Formatting failed")
    formatted_text = payload.get("refinedText", "")
    if not formatted_text:
        raise RuntimeError("Formatter returned empty text")
    return formatted_text


# ---------------------------------------------------------------------------
# Shared audio-processing pipeline
# ---------------------------------------------------------------------------

def process_audio_bytes(
    audio_bytes: bytes,
    mode: str,
    translate: bool,
    api_key: str,
    processing_mode: str,
    run_agent_query: bool = True,
    ghost: bool = False,
) -> dict:
    """Transcribe WAV bytes and run the mode-appropriate post-processing.

    This is the shared pipeline used by both the live recording flow
    (``_stop_recording``) and the failed-recording retry CLI. It performs
    multipart upload, transcription, and the agent/refine/raw dispatch, but
    deliberately avoids side effects on the overlay, paste handler, or the
    failed-recording lifecycle so callers can compose it freely.

    Args:
        audio_bytes: Raw WAV file bytes.
        mode: Effective mode (``agent``, ``raw``, ``outline``,
            ``developer``, etc.).
        translate: Whether translation was requested.
        api_key: User's Groq API key.
        processing_mode: Where processing occurs.
        run_agent_query: When True (the live default) agent-mode audio also
            runs the voice-agent query. When False (the retry default)
            agent-mode audio is transcribed only, leaving the web-search
            replay as an explicit opt-in.

    Returns:
        dict with keys: ``success`` (bool), ``text`` (final text),
        ``raw_text`` (transcript before refinement), ``error`` (str|None),
        ``stage`` ("transcribe"|"agent"|"refine"|"done"), ``word_count``,
        ``processing_time``, ``agent_failed`` (bool), ``refine_failed`` (bool).
    """
    transcribe_result = _transcribe_audio(audio_bytes, translate, api_key, processing_mode)

    if not transcribe_result.get("success"):
        error = transcribe_result.get("error") or transcribe_result.get("details") or "Transcription failed"
        return {
            "success": False,
            "text": "",
            "raw_text": "",
            "error": error,
            "stage": "transcribe",
            "word_count": 0,
            "processing_time": 0,
            "agent_failed": False,
            "refine_failed": False,
        }

    raw_text = transcribe_result.get("text", "")
    word_count = transcribe_result.get("wordCount", 0)
    processing_time = transcribe_result.get("processingTime", 0)
    log_info(f"Transcribed: {word_count} words, {processing_time}ms")

    final_text = raw_text
    agent_failed = False
    refine_failed = False
    stage = "done"

    if mode == "agent":
        if run_agent_query:
            log_info("Sending to voice agent...")
            agent_result = _agent_query(raw_text, ghost=ghost)
            if agent_result.get("success"):
                final_text = agent_result.get("answer", "")
                log_info(f"Agent answer: {len(final_text)} chars")
            else:
                error = agent_result.get("error") or "Agent query failed"
                log_error(f"Agent query failed: {error}")
                final_text = raw_text
                agent_failed = True
        else:
            log_info("Agent-mode retry: transcribing only (use --retry-agent-query to replay the web-search answer)")
    elif mode != "raw":
        refine_result = _refine_text(raw_text, mode, processing_mode, translate, api_key)
        if refine_result.get("success"):
            final_text = refine_result.get("refinedText", raw_text)
            log_info(f"Refined text: {len(final_text)} chars")
        else:
            error = refine_result.get("error") or refine_result.get("details") or "Refinement failed"
            log_warning(f"Refinement failed, using raw text: {error}")
            final_text = raw_text
            refine_failed = True

    return {
        "success": True,
        "text": final_text,
        "raw_text": raw_text,
        "error": None,
        "stage": stage,
        "word_count": word_count,
        "processing_time": processing_time,
        "agent_failed": agent_failed,
        "refine_failed": refine_failed,
    }
