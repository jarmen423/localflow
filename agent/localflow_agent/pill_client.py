"""Client wrapper for the native `localflow-pill` Rust/wgpu shader HUD.

Communicates over newline-delimited JSON on stdin/stdout (plus optional
localhost TCP for live theme reloads from `--color-picker`). Also provides
drop-in compatibility methods (`show`, `hide`, `show_status`) so it can
seamlessly replace Tkinter's `RecordingOverlay`, falling back gracefully if
the native binary has not been built yet.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from .config import log_debug, log_info, log_warning

DEFAULT_PILL_TCP_PORT = 47821


def find_pill_binary() -> Optional[Path]:
    """Locate the `localflow-pill` native binary if installed or built locally."""
    exe_name = "localflow-pill.exe" if sys.platform == "win32" else "localflow-pill"

    env_path = os.getenv("LOCALFLOW_PILL_BIN", "").strip()
    if env_path:
        p = Path(env_path).expanduser()
        if p.is_file():
            return p

    # Check repo build outputs relative to this package (agent/localflow_agent -> repo/pill/target)
    repo_root = Path(__file__).resolve().parents[2]
    candidates = [
        repo_root / "pill" / "target" / "release" / exe_name,
        repo_root / "pill" / "target" / "debug" / exe_name,
        Path.home() / ".local" / "bin" / exe_name,
        Path.home() / ".localflow" / "bin" / exe_name,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate

    which_hit = shutil.which(exe_name) or shutil.which("localflow-pill")
    return Path(which_hit) if which_hit else None


def notify_running_pill(payload: dict, port: int = DEFAULT_PILL_TCP_PORT, timeout: float = 0.4) -> bool:
    """Send a one-shot JSON command to a running `localflow-pill` via localhost TCP."""
    try:
        line = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
            sock.sendall(line)
        return True
    except OSError:
        return False


def prelaunch_booting_pill(tcp_port: int = DEFAULT_PILL_TCP_PORT) -> Optional[subprocess.Popen]:
    """Spawn `localflow-pill --booting` immediately at app launch for instant vortex feedback."""
    binary = find_pill_binary()
    if not binary:
        return None
    cmd = [str(binary), "--port", str(tcp_port), "--booting"]
    kwargs: dict = {
        "stdin": subprocess.PIPE,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.DEVNULL,
        "text": True,
        "encoding": "utf-8",
        "bufsize": 1,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        return subprocess.Popen(cmd, **kwargs)
    except Exception as exc:
        log_debug(f"Prelaunch booting pill failed: {exc}")
        return None


class PillOverlay:
    """Manages the `localflow-pill` subprocess and maps overlay calls to shader states."""

    def __init__(
        self,
        on_action: Optional[Callable[[dict], None]] = None,
        tcp_port: int = DEFAULT_PILL_TCP_PORT,
        fallback_overlay: Optional[object] = None,
    ) -> None:
        self._on_action = on_action
        self._tcp_port = tcp_port
        self._fallback = fallback_overlay
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._binary = find_pill_binary()
        self._last_level_sent = 0.0
        self._last_state = "hidden"

    @property
    def available(self) -> bool:
        if self._binary is None or not self._binary.is_file():
            self._binary = find_pill_binary()
        return self._binary is not None

    def set_action_handler(self, handler: Callable[[dict], None]) -> None:
        self._on_action = handler

    def adopt_process(self, proc: Optional[subprocess.Popen]) -> bool:
        """Attach a pre-launched `localflow-pill --booting` process cleanly."""
        if proc is None or proc.poll() is not None:
            return False
        with self._lock:
            self._proc = proc
            self._last_state = "booting"
        threading.Thread(
            target=self._read_actions_loop,
            args=(proc,),
            name="localflow-pill-actions",
            daemon=True,
        ).start()
        return True

    def _ensure_started(self) -> bool:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return True
            if not self.available or self._binary is None:
                return False

            cmd = [str(self._binary), "--port", str(self._tcp_port)]
            kwargs: dict = {
                "stdin": subprocess.PIPE,
                "stdout": subprocess.PIPE,
                "stderr": subprocess.DEVNULL,
                "text": True,
                "encoding": "utf-8",
                "bufsize": 1,
            }
            if sys.platform == "win32":
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

            try:
                self._proc = subprocess.Popen(cmd, **kwargs)
                log_info(f"Started GPU shader pill: {self._binary}")
                threading.Thread(
                    target=self._read_actions_loop,
                    args=(self._proc,),
                    name="localflow-pill-actions",
                    daemon=True,
                ).start()
                return True
            except Exception as exc:
                log_warning(f"Failed to start localflow-pill ({exc}); using fallback overlay")
                self._proc = None
                return False

    def _read_actions_loop(self, proc: subprocess.Popen) -> None:
        stdout = proc.stdout
        if stdout is None:
            return
        try:
            for raw in stdout:
                line = raw.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                handler = self._on_action
                if handler is not None:
                    try:
                        handler(event)
                    except Exception as exc:
                        log_debug(f"Pill action handler error: {exc}")
        except Exception:
            pass

    def _send(self, payload: dict) -> bool:
        if not self._ensure_started():
            return False
        with self._lock:
            proc = self._proc
            if proc is None or proc.stdin is None or proc.poll() is not None:
                return False
            try:
                proc.stdin.write(json.dumps(payload, separators=(",", ":")) + "\n")
                proc.stdin.flush()
                return True
            except Exception as exc:
                log_debug(f"Pill IPC write failed: {exc}")
                return False

    # ------------------------------------------------------------------
    # Rich native pill API
    # ------------------------------------------------------------------

    def set_state(
        self,
        state: str,
        *,
        level: Optional[float] = None,
        progress: Optional[float] = None,
        unheard: Optional[int] = None,
        duration_ms: Optional[int] = None,
    ) -> bool:
        self._last_state = state
        payload: dict = {"cmd": "state", "state": state}
        if level is not None:
            payload["level"] = max(0.0, min(1.0, float(level)))
        if progress is not None:
            payload["progress"] = max(0.0, min(1.0, float(progress)))
        if unheard is not None:
            payload["unheard"] = int(unheard)
        if duration_ms is not None:
            payload["duration_ms"] = int(duration_ms)
        return self._send(payload)

    def send_level(self, level: float, progress: Optional[float] = None) -> None:
        now = time.monotonic()
        # Cap IPC rate at ~45 Hz so stdin never backs up.
        if now - self._last_level_sent < 0.022:
            return
        self._last_level_sent = now
        payload: dict = {"cmd": "level", "level": max(0.0, min(1.0, float(level)))}
        if progress is not None:
            payload["progress"] = max(0.0, min(1.0, float(progress)))
        self._send(payload)

    def reload_theme(self) -> bool:
        if self._send({"cmd": "reload_theme"}):
            return True
        return notify_running_pill({"cmd": "reload_theme"}, port=self._tcp_port)

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                if proc.stdin:
                    proc.stdin.write('{"cmd":"quit"}\n')
                    proc.stdin.flush()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Drop-in compatibility with legacy RecordingOverlay methods
    # ------------------------------------------------------------------

    def show(self, translating: bool = False) -> None:
        state = "translating" if translating else "dictating"
        if not self.set_state(state):
            if self._fallback is not None:
                self._fallback.show()

    def hide(self) -> None:
        if not self.set_state("hidden"):
            if self._fallback is not None:
                self._fallback.hide()

    def show_status(self, text: str, bg_color: str = "#2d2d44", duration: float = 1.6) -> None:
        """Map legacy RecordingOverlay status banners onto semantic pill states."""
        low = (text or "").lower()
        duration_ms = int(duration * 1000) if duration and duration > 0 else None

        if any(k in low for k in ("fail", "error", "disabled", "no selection", "saved for recovery")):
            state = "error"
        elif any(k in low for k in ("done", "cleaned up", "formatted", "copied", "pasted")):
            state = "done"
        elif any(k in low for k in ("format", "clean", "polishing", "refin", "thinking")):
            state = "refining"
        elif any(k in low for k in ("transcrib", "processing", "sending")):
            state = "transcribing"
        elif any(k in low for k in ("speak", "playing", "reading")):
            state = "speaking"
        elif "pause" in low:
            state = "paused"
        elif any(k in low for k in ("done", "cleaned up", "formatted", "copied", "pasted")):
            state = "done"
        else:
            state = "refining"

        if not self.set_state(state, duration_ms=duration_ms):
            if self._fallback is not None:
                self._fallback.show_status(text, bg_color=bg_color, duration=duration)
