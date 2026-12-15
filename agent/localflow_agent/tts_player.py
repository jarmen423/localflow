"""Highlight-to-TTS and precision playback controller for LocalFlow.

Pipeline:
    highlighted text -> speech-rewrite filter LLM (Groq Qwen / Cerebras / OpenRouter)
                     -> TTS synthesis (HeyGen Voice Turbo Free or OpenRouter TTS)
                     -> seekable `mpv` playback with live progress & pill integration

Controls (via global hotkeys or hovering the GPU shader pill):
    - Pause / Resume
    - Seek back / forward by 1 second (exact)
    - Scrub to any percentage on the hovered pill timeline
    - Skip / Stop
    - Replay newest clip from local cache ($0)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from .config import CONFIG, CONFIG_DIR, _load_config_file, log_debug, log_error, log_info, log_warning

TTS_AUDIO_DIR = CONFIG_DIR / "tts-audio"
TTS_HISTORY_FILE = CONFIG_DIR / "tts-history.jsonl"
DEFAULT_HEYGEN_VOICE_ID = "83548de556df48ba8c09c42a57c51d85"  # Nadine (public)
DEFAULT_HEYGEN_MODEL = "heygen-voice-1-turbo-free"
DEFAULT_GROQ_FILTER_MODEL = "qwen/qwen3.8-27b"
MPV_IPC_PATH = (
    r"\\.\pipe\localflow-tts-mpv"
    if sys.platform == "win32"
    else str(CONFIG_DIR / "mpv-tts.sock")
)

SPEECH_REWRITE_SYSTEM_PROMPT = """You turn written text into what a person would say out loud naturally. Your output goes straight into a text-to-speech engine and is played to the user.

What to say:
- Preserve the core meaning, answer, or substance clearly. For very long dense technical text, keep the key takeaways and anything actionable concise (aim for under {max_words} words unless the text is short prose meant to be heard in full).
- Keep the original voice and meaning. Add no greetings, sign-offs, or extra opinions.
- If the text is already short and easy to say aloud, return it almost unchanged.

How to say it:
- Plain sentences, the way people talk. Use commas and periods for natural pauses; no lists, markdown, headings, bold, emoji, parentheses, or brackets.
- Never read out raw code blocks, file paths, URLs, hashes, stack traces, or table syntax. Refer to them naturally ("the settings file", "the link").
- Expand symbols and numbers cleanly into spoken words ("version two point one", "about forty percent").
- Match the language of the input text.

Output ONLY the words to be spoken."""


def _parse_dotenv(path: Path) -> dict[str, str]:
    keys: dict[str, str] = {}
    if not path.is_file():
        return keys
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$", line)
            if m and m.group(2):
                keys[m.group(1)] = m.group(2).strip("\"'")
    except Exception:
        pass
    return keys


def load_tts_keys() -> dict[str, str]:
    """Load API keys with precedence: env vars > ~/.localflow/config.json > ~/.agent-voice/.env."""
    keys: dict[str, str] = {}

    # 1. Fallback: reuse keys already saved in ~/.agent-voice/.env
    agent_voice_env = Path.home() / ".agent-voice" / ".env"
    keys.update(_parse_dotenv(agent_voice_env))

    # 2. LocalFlow config.json
    cfg = _load_config_file()
    mapping = {
        "GROQ_API_KEY": cfg.get("api_key") or cfg.get("groq_api_key"),
        "CEREBRAS_API_KEY": cfg.get("cerebras_api_key"),
        "HEYGEN_API_KEY": cfg.get("heygen_api_key"),
        "OPENROUTER_API_KEY": cfg.get("openrouter_api_key"),
        "ANTHROPIC_API_KEY": cfg.get("anthropic_api_key"),
    }
    for k, v in mapping.items():
        if v:
            keys[k] = str(v).strip()

    # 3. Environment variables always win
    for k in ("HEYGEN_API_KEY", "GROQ_API_KEY", "CEREBRAS_API_KEY", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY"):
        if os.getenv(k):
            keys[k] = os.getenv(k, "").strip()

    return keys


def _plain_clean(text: str, max_words: int = 180) -> str:
    """Fast no-LLM markdown stripper used as fallback when no filter key is available."""
    t = re.sub(r"```[\s\S]*?```", " ", text)
    t = re.sub(r"^\s*\|.*\|\s*$", " ", t, flags=re.MULTILINE)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"`([^`]+)`", r"\1", t)
    t = re.sub(r"https?://\S+", "a link", t)
    t = re.sub(r"^\s{0,3}#{1,6}\s+", "", t, flags=re.MULTILINE)
    t = re.sub(r"^\s*[-*+]\s+", "", t, flags=re.MULTILINE)
    t = re.sub(r"^\s*\d+[.)]\s+", "", t, flags=re.MULTILINE)
    t = re.sub(r"[*_~>#\[\]{}<>|]", " ", t)
    t = re.sub(r"\s*\n+\s*", ". ", t)
    t = re.sub(r"\s+", " ", t).strip()
    words = t.split()
    if len(words) > max_words:
        t = " ".join(words[:max_words])
        cut = max(t.rfind(". "), t.rfind("? "), t.rfind("! "))
        if cut > len(t) * 0.5:
            t = t[: cut + 1]
    return t


def _looks_plain(text: str) -> bool:
    return len(text) < 220 and not re.search(r"[`#*|_\[\]<>{}]|https?://|[\\/][\w.-]+[\\/]", text)


def _strip_think(text: str) -> str:
    text = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^[\s\S]*</think>", "", text, flags=re.IGNORECASE)
    return text.strip()


def rewrite_for_speech(text: str, max_words: int = 160, timeout: float = 10.0) -> tuple[str, str]:
    """Rewrite highlighted text for natural speech via Groq Qwen -> Cerebras -> plain fallback."""
    cleaned_in = text.strip()
    if not cleaned_in:
        return "", "empty"
    if _looks_plain(cleaned_in):
        return re.sub(r"\s+", " ", cleaned_in), "as-is"

    keys = load_tts_keys()
    system_prompt = SPEECH_REWRITE_SYSTEM_PROMPT.format(max_words=max_words)
    user_msg = f"<text>\n{cleaned_in[:20000]}\n</text>"

    providers = [
        ("groq", "https://api.groq.com/openai/v1/chat/completions", keys.get("GROQ_API_KEY", ""), DEFAULT_GROQ_FILTER_MODEL),
        ("cerebras", "https://api.cerebras.ai/v1/chat/completions", keys.get("CEREBRAS_API_KEY", ""), "qwen-3-235b-a22b-instruct-2507"),
    ]

    for name, url, api_key, model in providers:
        if not api_key:
            continue
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        for extra in ({"reasoning_effort": "none"}, {}):
            try:
                body = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_msg},
                    ],
                    "temperature": 0.3,
                    "max_completion_tokens": 700,
                    **extra,
                }
                import requests

                resp = requests.post(url, headers=headers, json=body, timeout=timeout)
                if resp.ok:
                    data = resp.json()
                    content = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
                    spoken = _strip_think(content)
                    spoken = re.sub(r"[\[\]<>*_`#]", " ", spoken)
                    spoken = re.sub(r"\s+", " ", spoken).strip()
                    if spoken:
                        return spoken, f"{name}:{model}"
                elif resp.status_code != 400:
                    break
            except Exception as exc:
                log_debug(f"TTS filter {name} failed: {exc}")
                break

    return _plain_clean(cleaned_in, max_words=max_words), "plain-clean"


def _heygen_auth(keys: dict[str, str]) -> Optional[dict[str, str]]:
    if keys.get("HEYGEN_API_KEY"):
        return {"X-Api-Key": keys["HEYGEN_API_KEY"]}
    creds = Path.home() / ".heygen" / "credentials"
    if creds.is_file():
        try:
            data = json.loads(creds.read_text(encoding="utf-8"))
            tok = (data.get("oauth") or {}).get("access_token")
            if tok:
                return {"Authorization": f"Bearer {tok}"}
        except Exception:
            pass
    return None


def synthesize_to_file(text: str, out_path: Path) -> Path:
    """Synthesize `text` to an MP3 file using HeyGen Voice Turbo Free (or OpenRouter fallback)."""
    keys = load_tts_keys()
    cfg = _load_config_file()
    voice_id = cfg.get("tts_voice_id") or os.getenv("LOCALFLOW_TTS_VOICE_ID") or DEFAULT_HEYGEN_VOICE_ID
    tts_model = cfg.get("tts_model") or os.getenv("LOCALFLOW_TTS_MODEL") or DEFAULT_HEYGEN_MODEL

    out_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = out_path.with_suffix(".mp3.part")

    import requests

    auth = _heygen_auth(keys)
    if auth:
        body = {
            "model": tts_model,
            "voice_id": voice_id,
            "text": text[:9500],
            "output_format": {"encoding": "mp3", "sample_rate_hertz": 44100, "bitrate_bps": 128000},
            "language": "en",
        }
        resp = requests.post(
            "https://api.heygen.com/v3/models/audio/tts/stream",
            headers={**auth, "Content-Type": "application/json"},
            json=body,
            stream=True,
            timeout=90,
        )
        if not resp.ok:
            raise RuntimeError(f"HeyGen TTS {resp.status_code}: {resp.text[:300]}")
        with open(part_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=16384):
                if chunk:
                    f.write(chunk)
        part_path.replace(out_path)
        return out_path

    if keys.get("OPENROUTER_API_KEY"):
        or_model = cfg.get("openrouter_tts_model") or "heygen/heygen-voice-1-turbo-free"
        resp = requests.post(
            "https://openrouter.ai/api/v1/audio/speech",
            headers={
                "Authorization": f"Bearer {keys['OPENROUTER_API_KEY']}",
                "Content-Type": "application/json",
            },
            json={"model": or_model, "input": text[:9500], "response_format": "mp3"},
            stream=True,
            timeout=90,
        )
        if not resp.ok:
            raise RuntimeError(f"OpenRouter TTS {resp.status_code}: {resp.text[:300]}")
        with open(part_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=16384):
                if chunk:
                    f.write(chunk)
        part_path.replace(out_path)
        return out_path

    raise RuntimeError(
        "No TTS key found. Set HEYGEN_API_KEY (or OPENROUTER_API_KEY) in ~/.localflow/config.json or ~/.agent-voice/.env"
    )


def _prune_audio_cache(keep: int = 30) -> None:
    try:
        files = sorted(TTS_AUDIO_DIR.glob("*.mp3"))
        for old in files[: max(0, len(files) - keep)]:
            old.unlink(missing_ok=True)
    except Exception:
        pass


def _mpv_ipc(command: list, pipe_path: str = MPV_IPC_PATH, expect_reply: bool = False) -> Optional[dict]:
    """Send one JSON IPC command to running `mpv` (supports Windows named pipe & Unix socket)."""
    payload = (json.dumps({"command": command}) + "\n").encode("utf-8")
    try:
        if sys.platform == "win32":
            with open(pipe_path, "r+b", buffering=0) as pipe:
                pipe.write(payload)
                if expect_reply:
                    raw = pipe.readline()
                    if raw:
                        return json.loads(raw.decode("utf-8", errors="ignore"))
                return {"error": "success"}
        else:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.8)
                sock.connect(pipe_path)
                sock.sendall(payload)
                if expect_reply:
                    buf = b""
                    while not buf.endswith(b"\n"):
                        chunk = sock.recv(4096)
                        if not chunk:
                            break
                        buf += chunk
                    if buf:
                        return json.loads(buf.decode("utf-8", errors="ignore"))
                return {"error": "success"}
    except Exception:
        return None


def _mpv_get_float(prop: str, pipe_path: str = MPV_IPC_PATH) -> Optional[float]:
    res = _mpv_ipc(["get_property", prop], pipe_path=pipe_path, expect_reply=True)
    if res and res.get("error") == "success" and res.get("data") is not None:
        try:
            return float(res["data"])
        except (TypeError, ValueError):
            return None
    return None


class TtsPlayer:
    """Seekable `mpv`-backed TTS player integrated directly with `PillOverlay`."""

    def __init__(self, overlay) -> None:
        self.overlay = overlay
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._paused = False
        self._last_file: Optional[Path] = None
        self._playing = False
        self._stop_poll = threading.Event()
        self._mpv_bin = shutil.which("mpv")

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    @property
    def is_paused(self) -> bool:
        return self._paused

    def handle_pill_action(self, event: dict) -> None:
        """Dispatch interactive pill hover actions (`toggle_pause`, `seek_rel`, `seek_pct`, `skip`)."""
        action = event.get("action")
        if action == "toggle_pause":
            self.toggle_pause()
        elif action == "seek_rel":
            self.seek_relative(float(event.get("seconds", -1.0)))
        elif action == "seek_pct":
            self.seek_percent(float(event.get("value", 0.0)))
        elif action == "skip":
            self.stop()
        elif action == "play_unheard":
            self.replay_last()

    def speak_text(self, raw_text: str, *, raw: bool = False, source_label: str = "Selection") -> None:
        """Rewrite -> synthesize -> play text on a background worker thread."""
        threading.Thread(
            target=self._run_speak,
            args=(raw_text, raw, source_label),
            name="localflow-tts-worker",
            daemon=True,
        ).start()

    def _run_speak(self, raw_text: str, raw: bool, source_label: str) -> None:
        try:
            self.stop(hide_pill=False)
            if hasattr(self.overlay, "set_state"):
                self.overlay.set_state("refining")
            else:
                self.overlay.show_status("Polishing for speech...", duration=0)

            spoken, via = (raw_text.strip(), "raw") if raw else rewrite_for_speech(raw_text)
            if not spoken:
                self.overlay.hide()
                return

            ts_ms = int(time.time() * 1000)
            audio_path = TTS_AUDIO_DIR / f"{ts_ms}.mp3"
            log_info(f"TTS [{source_label}] via={via} ({len(spoken)} chars) -> synthesizing...")
            synthesize_to_file(spoken, audio_path)
            _prune_audio_cache()

            try:
                TTS_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
                with open(TTS_HISTORY_FILE, "a", encoding="utf-8") as f:
                    f.write(
                        json.dumps({"at": ts_ms, "from": source_label, "text": spoken, "file": str(audio_path)})
                        + "\n"
                    )
            except Exception:
                pass

            self._play_file(audio_path)
        except Exception as exc:
            log_error(f"Highlight-to-TTS failed: {exc}")
            if hasattr(self.overlay, "set_state"):
                self.overlay.set_state("error", duration_ms=1800)
            else:
                self.overlay.show_status("TTS failed", bg_color="#7a2e2e")

    def replay_last(self) -> bool:
        """Instant $0 replay of the most recent synthesized clip."""
        target = self._last_file
        if target is None or not target.is_file():
            files = sorted(TTS_AUDIO_DIR.glob("*.mp3"))
            if not files:
                return False
            target = files[-1]
        threading.Thread(target=self._play_file, args=(target,), daemon=True).start()
        return True

    def _play_file(self, audio_path: Path) -> None:
        if not self._mpv_bin:
            self._mpv_bin = shutil.which("mpv")
        if not self._mpv_bin:
            raise RuntimeError("mpv not found on PATH — install mpv for seekable TTS playback")

        self.stop(hide_pill=False)
        if sys.platform != "win32":
            try:
                Path(MPV_IPC_PATH).unlink(missing_ok=True)
            except Exception:
                pass

        args = [
            self._mpv_bin,
            "--no-video",
            "--really-quiet",
            "--no-terminal",
            "--force-window=no",
            "--no-config",
            "--cache=yes",
            "--demuxer-max-back-bytes=16M",
            "--force-seekable=yes",
            f"--input-ipc-server={MPV_IPC_PATH}",
            str(audio_path),
        ]
        kwargs: dict = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

        with self._lock:
            self._last_file = audio_path
            self._paused = False
            self._playing = True
            self._stop_poll.clear()
            self._proc = subprocess.Popen(args, **kwargs)
            proc = self._proc

        if hasattr(self.overlay, "set_state"):
            self.overlay.set_state("speaking", level=0.45, progress=0.0)
        else:
            self.overlay.show_status("Speaking...", duration=0)

        # Poll mpv playback progress at ~15 Hz while active so pill timeline stays live.
        t0 = time.monotonic()
        while proc.poll() is None and not self._stop_poll.is_set():
            pos = _mpv_get_float("time-pos")
            dur = _mpv_get_float("duration")
            if pos is not None and dur is not None and dur > 0.05:
                pct = max(0.0, min(1.0, pos / dur))
                if hasattr(self.overlay, "send_level") and not self._paused:
                    # Smooth vocal cadence synced with live progress
                    t = time.monotonic() - t0
                    lvl = 0.42 + 0.25 * abs(__import__("math").sin(t * 7.2))
                    self.overlay.send_level(lvl, progress=pct)
            self._stop_poll.wait(0.065)

        with self._lock:
            finished_mine = self._proc is proc
            if finished_mine:
                self._proc = None
                self._playing = False
                self._paused = False

        if finished_mine and not self._stop_poll.is_set():
            self.overlay.hide()

    def toggle_pause(self) -> bool:
        if not self.is_active:
            return False
        self._paused = not self._paused
        _mpv_ipc(["set_property", "pause", self._paused])
        if hasattr(self.overlay, "set_state"):
            pos = _mpv_get_float("time-pos")
            dur = _mpv_get_float("duration")
            pct = (pos / dur) if (pos is not None and dur and dur > 0) else None
            self.overlay.set_state("paused" if self._paused else "speaking", progress=pct)
        log_info("TTS paused" if self._paused else "TTS resumed")
        return True

    def seek_relative(self, seconds: float) -> bool:
        """Seek backward or forward by exact seconds (e.g. -1.0 or +1.0)."""
        if not self.is_active:
            return False
        _mpv_ipc(["seek", float(seconds), "relative", "exact"])
        pos = _mpv_get_float("time-pos")
        dur = _mpv_get_float("duration")
        if pos is not None and dur and dur > 0 and hasattr(self.overlay, "send_level"):
            self.overlay.send_level(0.35 if not self._paused else 0.05, progress=max(0.0, min(1.0, pos / dur)))
        log_debug(f"TTS seek {seconds:+.1f}s")
        return True

    def seek_percent(self, pct: float) -> bool:
        """Jump directly to `pct` (`0.0..=1.0`) — driven by dragging/clicking the hovered pill timeline."""
        if not self.is_active:
            return False
        clamped = max(0.0, min(1.0, float(pct)))
        _mpv_ipc(["seek", clamped * 100.0, "absolute-percent", "exact"])
        if hasattr(self.overlay, "send_level"):
            self.overlay.send_level(0.35 if not self._paused else 0.05, progress=clamped)
        return True

    def stop(self, hide_pill: bool = True) -> None:
        self._stop_poll.set()
        with self._lock:
            proc = self._proc
            self._proc = None
            self._playing = False
            self._paused = False
        if proc is not None and proc.poll() is None:
            try:
                _mpv_ipc(["quit"])
                proc.wait(timeout=0.5)
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass
        if hide_pill:
            self.overlay.hide()
