#!/usr/bin/env python3
"""LocalFlow Desktop Agent - System-wide dictation client with hosted API.

This module provides the LocalFlow Desktop Agent, a system-wide dictation tool that
captures audio via global hotkeys and sends it to the hosted LocalFlow API for
real-time transcription and AI-powered refinement. It serves as the client-side
component of the LocalFlow voice-to-text infrastructure.

Purpose & Reasoning:
    The agent was created to provide seamless, hands-free dictation capabilities
    across all applications on the desktop. Unlike traditional dictation software
    that requires switching contexts, this agent uses global hotkeys (via pynput)
    to capture audio at any time, then sends it via HTTP POST to the hosted
    LocalFlow API (dictate.agentmemorylabs.com) for transcription and LLM-based
    refinement. Users bring their own Groq API key (BYOK) for cloud transcription.

Dependencies:
    External Services:
        - LocalFlow hosted API (default: https://dictate.agentmemorylabs.com)
        - Groq API (user-provided key for transcription)

    Internal Modules:
        - config: Configuration, logging, env loading
        - recording: AudioRecorder, PasteHandler
        - api: HTTP communication and process_audio_bytes pipeline
        - recovery: Failed-recording lifecycle and retry logic
        - hotkeys: Global hotkey listener setup

    Python Packages:
        - pynput: Global hotkey listening across all applications
        - sounddevice: Cross-platform audio capture from default input device
        - scipy: WAV file encoding for audio transmission
        - requests: HTTP client for API communication
        - pyperclip: Clipboard operations for text insertion
        - pyautogui: Cross-platform GUI automation for paste simulation
        - numpy: Audio buffer manipulation and WAV data processing
        - python-dotenv: Environment variable loading from .env files

Role in Codebase:
    This is the primary client-side entry point for desktop users. It is
    instantiated by users running the LocalFlow desktop agent and communicates
    with the hosted LocalFlow API to process voice dictation. The agent handles:
    hotkey detection, audio capture, API communication, and automatic text
    insertion at the cursor position.

Usage:
    localflow-agent

Configuration:
    Set environment variables in .env file or modify the CONFIG section.
    Key settings include LOCALFLOW_API_URL, LOCALFLOW_HOTKEY, and GROQ_API_KEY.
    On first run, the agent will prompt for a Groq API key and save it to
    ~/.localflow/config.json.

Example:
    $ localflow-agent
    [2024-01-15 10:30:00] [INFO] LocalFlow Desktop Agent
    [2024-01-15 10:30:00] [INFO] Listening for hotkey: alt+l
"""

import os
import sys
import argparse
import importlib.util
import json
import subprocess
import webbrowser
import time
import threading
from pathlib import Path
from typing import Optional

# Lightweight internal imports (pure stdlib / zero heavy third-party imports at
# module load time so `localflow.exe` launches the boot vortex in <50 ms).
from .config import (
    CONFIG,
    CONFIG_DIR,
    CLIENT_VERSION,
    _ensure_api_key,
    _load_config_file,
    _bool_setting,
    _float_setting,
    _string_setting,
    log,
    log_info,
    log_error,
    log_debug,
    log_warning,
)
from .recording import AudioRecorder, PasteHandler, prewarm_audio_stack
from .pill_client import (
    PillOverlay,
    find_pill_binary,
    notify_running_pill,
    prelaunch_booting_pill,
)
from .tts_player import TtsPlayer
from .ready_chime import play_ready_chime_async
from .desktop_app import (
    ensure_desktop_app_installed,
    find_gui_launcher,
    install_desktop_app,
    is_autostart_enabled,
    is_desktop_app_installed,
    set_autostart,
    uninstall_desktop_app,
)
from .tray_icon import (
    SingleInstanceGuard,
    WindowsTrayIcon,
    request_graceful_tray_shutdown,
    set_windows_app_user_model_id,
)
from .audio_control import SystemAudioController


# ============================================
# LOCALFLOW AGENT
# ============================================


class LocalFlowAgent:
    """Main orchestrator coordinating all agent components.

    The LocalFlowAgent is the central controller that manages the entire
    dictation workflow. It coordinates between the AudioRecorder for
    capture, PasteHandler for text insertion, RecordingOverlay for
    visual feedback, and the hosted API for transcription and refinement.

    This class implements the core state machine for recording sessions,
    sends audio via HTTP POST to the hosted API, and processes responses
    to trigger text insertion.

    Key Technologies/APIs:
        - requests.post: HTTP communication with the hosted API
        - pynput.keyboard: Global hotkey registration across all apps
        - threading.Thread: Background overlay threads
        - time.time: Millisecond timestamps for server synchronization

    Attributes:
        recorder: AudioRecorder instance for audio capture.
        paste_handler: PasteHandler instance for text insertion.
        overlay: RecordingOverlay instance for visual feedback.
        api_key: User's Groq API key for BYOK cloud transcription.
        mode: Current processing mode (developer, concise, etc.).
        processing_mode: Where processing occurs (cloud, local, etc.).
        hotkey: Current global hotkey configuration string.
        format_hotkey: LLM formatting hotkey configuration.
        running: Boolean indicating if agent main loop is active.
        hotkey_pressed: Boolean tracking if hotkey is currently held.
        format_mode_active: Whether format hotkey was used.
        pasting_in_progress: Flag to prevent keyboard interference.

    Example:
        >>> agent = LocalFlowAgent()
        >>> agent.run()  # Blocks until interrupted
    """

    def __init__(self) -> None:
        """Initialize the LocalFlowAgent and all subcomponents.

        Creates instances of all required components (AudioRecorder,
        PasteHandler, RecordingOverlay). The agent communicates with
        the hosted API via HTTP POST instead of WebSocket.

        Returns:
            None
        """
        fallback_overlay = None
        if find_pill_binary() is None:
            from .recording_overlay import RecordingOverlay

            fallback_overlay = RecordingOverlay()
        self.overlay = PillOverlay(fallback_overlay=fallback_overlay)
        self.tts_player = TtsPlayer(self.overlay)
        self.overlay.set_action_handler(self.tts_player.handle_pill_action)
        self.recorder = AudioRecorder(on_level=self.overlay.send_level)
        self.paste_handler = PasteHandler(self)
        self.api_key = CONFIG.api_key
        self.mode = CONFIG.mode
        self.processing_mode = CONFIG.processing_mode
        # Hotkeys are resolved with env > config.json > CONFIG default. Previously
        # these were read from env only, so config.json could never override them.
        # ``_string_setting`` makes ~/.localflow/config.json authoritative while
        # keeping the existing env-var override behavior unchanged.
        config_data = _load_config_file()
        self.hotkey = _string_setting(config_data, "hotkey", "LOCALFLOW_HOTKEY", CONFIG.hotkey)
        self.format_hotkey = _string_setting(config_data, "format_hotkey", "LOCALFLOW_FORMAT_HOTKEY", CONFIG.format_hotkey)
        self.translate_hotkey = _string_setting(
            config_data, "translate_hotkey", "LOCALFLOW_TRANSLATE_HOTKEY", CONFIG.translate_hotkey
        )
        self.cleanup_hotkey = _string_setting(
            config_data, "cleanup_hotkey", "LOCALFLOW_CLEANUP_HOTKEY", CONFIG.cleanup_hotkey
        )
        self.selection_format_hotkey = _string_setting(
            config_data, "selection_format_hotkey", "LOCALFLOW_SELECTION_FORMAT_HOTKEY", CONFIG.selection_format_hotkey
        )
        self.agent_hotkey = _string_setting(config_data, "agent_hotkey", "LOCALFLOW_AGENT_HOTKEY", CONFIG.agent_hotkey)
        # Toggle dictation hotkeys (press once to start, press again to stop).
        self.toggle_hotkey = _string_setting(
            config_data, "toggle_hotkey", "LOCALFLOW_TOGGLE_HOTKEY", CONFIG.toggle_hotkey
        )
        self.toggle_hotkey_secondary = _string_setting(
            config_data, "toggle_hotkey_secondary", "LOCALFLOW_TOGGLE_HOTKEY_2", CONFIG.toggle_hotkey_secondary
        )
        self.tts_hotkey = _string_setting(config_data, "tts_hotkey", "LOCALFLOW_TTS_HOTKEY", CONFIG.tts_hotkey)
        self.tts_pause_hotkey = _string_setting(
            config_data, "tts_pause_hotkey", "LOCALFLOW_TTS_PAUSE_HOTKEY", CONFIG.tts_pause_hotkey
        )
        self.tts_back_hotkey = _string_setting(
            config_data, "tts_back_hotkey", "LOCALFLOW_TTS_BACK_HOTKEY", CONFIG.tts_back_hotkey
        )
        self.tts_forward_hotkey = _string_setting(
            config_data, "tts_forward_hotkey", "LOCALFLOW_TTS_FORWARD_HOTKEY", CONFIG.tts_forward_hotkey
        )
        self.tts_skip_hotkey = _string_setting(
            config_data, "tts_skip_hotkey", "LOCALFLOW_TTS_SKIP_HOTKEY", CONFIG.tts_skip_hotkey
        )
        self.tts_seek_step_seconds = max(
            0.25,
            _float_setting(
                config_data,
                "tts_seek_step_seconds",
                "LOCALFLOW_TTS_SEEK_STEP",
                CONFIG.tts_seek_step_seconds,
            ),
        )
        self.selection_format_default_target = CONFIG.selection_format_default_target
        self.selection_formatter_enabled = CONFIG.selection_formatter_enabled
        self.save_failed_recordings = _bool_setting(
            config_data,
            "save_failed_recordings",
            "LOCALFLOW_SAVE_FAILED_RECORDINGS",
            CONFIG.save_failed_recordings,
        )
        self.failed_recordings_dir = Path(
            _string_setting(
                config_data,
                "failed_recordings_dir",
                "LOCALFLOW_FAILED_RECORDINGS_DIR",
                CONFIG.failed_recordings_dir,
            )
        ).expanduser()
        self.failed_recordings_retention_hours = max(
            0.0,
            _float_setting(
                config_data,
                "failed_recordings_retention_hours",
                "LOCALFLOW_FAILED_RECORDINGS_RETENTION_HOURS",
                CONFIG.failed_recordings_retention_hours,
            ),
        )
        # Successful-transcription history keeps the returned TEXT (never the
        # audio) so a non-API loss — released the hotkey early, paste missed
        # the window, keyboard didn't register — can be recovered from the
        # Recovery Console by copying saved text without a new API call.
        self.save_history = _bool_setting(
            config_data,
            "save_history",
            "LOCALFLOW_SAVE_HISTORY",
            CONFIG.save_history,
        )
        self.history_dir = Path(
            _string_setting(
                config_data,
                "history_dir",
                "LOCALFLOW_HISTORY_DIR",
                CONFIG.history_dir,
            )
        ).expanduser()
        self.history_retention_hours = max(
            0.0,
            _float_setting(
                config_data,
                "history_retention_hours",
                "LOCALFLOW_HISTORY_RETENTION_HOURS",
                CONFIG.history_retention_hours,
            ),
        )
        self.running = True
        self.hotkey_pressed = False
        self.format_mode_active = False
        self.translate_mode_active = False
        self.agent_mode_active = False
        self.pasting_in_progress = False
        # Which trigger started the current recording. "hold" recordings stop on
        # hotkey release; "toggle" recordings only stop on a second toggle press.
        # None when idle. Read by hotkeys.on_release to gate the stop path.
        self.recording_source: Optional[str] = None
        # Debounce timestamp for the toggle callback; avoids an instant
        # start->stop if pynput double-fires the toggle combo on one press.
        self.last_toggle_time: float = 0.0
        self.ghost_mode = _bool_setting(
            config_data,
            "ghost_mode",
            "LOCALFLOW_GHOST_MODE",
            CONFIG.ghost_mode,
        )
        self.ready_sound_enabled = _bool_setting(
            config_data,
            "ready_sound_enabled",
            "LOCALFLOW_READY_SOUND",
            CONFIG.ready_sound_enabled,
        )
        self.ready_sound_volume = max(
            0.0,
            min(
                1.0,
                _float_setting(
                    config_data,
                    "ready_sound_volume",
                    "LOCALFLOW_READY_SOUND_VOLUME",
                    CONFIG.ready_sound_volume,
                ),
            ),
        )
        self.audio_controller = SystemAudioController(lazy=True)

    def play_ready_signal(self, duration_ms: int = 1150, from_booting: bool = False) -> None:
        """Morph vortex into the pill with emerald green phosphor and play the ready chime."""
        try:
            if hasattr(self.overlay, "set_state"):
                self.overlay.set_state("ready", duration_ms=duration_ms)
        except Exception as exc:
            log_debug(f"Ready pill animation skipped: {exc}")

        if self.ready_sound_enabled and self.ready_sound_volume > 0.0:
            # When morphing out of the live booting vortex, emerald bloom hits ~0.28s later;
            # when starting fresh from hidden, it hits ~0.52s later.
            chime_delay = 0.28 if from_booting else 0.52
            play_ready_chime_async(
                delay_s=chime_delay,
                volume=self.ready_sound_volume,
                should_cancel=lambda: (not self.running) or self.recorder.is_recording(),
            )

    # ------------------------------------------------------------------
    # Recording lifecycle (called by hotkey callbacks)
    # ------------------------------------------------------------------

    def _start_recording(self, format_mode: bool = False, translate_mode: bool = False, agent_mode: bool = False, source: str = "hold") -> None:
        """Initiate audio recording session.

        Starts the AudioRecorder and displays the visual overlay.
        Sets the mode flags (format/translate) which determine how
        the transcription is processed.

        Args:
            format_mode: If True, uses LLM formatting/outline mode.
            translate_mode: If True, uses translation mode.
            agent_mode: If True, uses voice agent Q&A mode.
            source: Which trigger started this recording. "hold" (default)
                recordings are stopped by the hotkey release listener;
                "toggle" recordings are only stopped by a second toggle
                press. Set on a successful start only and reset in
                ``_stop_recording``.

        Returns:
            None
        """
        if self.recorder.start():
            self.overlay.show(translating=translate_mode)
            # Mute system audio to prevent background sources from interfering with mic
            self.audio_controller.mute_for_recording()
            # Record the trigger so on_release only auto-stops hold sessions.
            self.recording_source = source

            if agent_mode:
                log_info("🤖 Agent mode recording started")
            elif translate_mode:
                log_info("🌐 Translation mode recording started")
            elif format_mode:
                log_info("📝 Format mode recording started")
            else:
                log_info("Recording started")

            self.format_mode_active = format_mode
            self.translate_mode_active = translate_mode
            self.agent_mode_active = agent_mode

            if format_mode:
                log_info("Format mode activated (Alt+M)")
            if translate_mode:
                log_info("Translation mode activated (Alt+T)")

    def _stop_recording(self) -> None:
        """Stop recording and process audio via the hosted API.

        Halts the audio recorder, hides the visual overlay, and sends the
        captured audio as multipart form data to the hosted API
        """
        # Clear the trigger up-front (before recorder.stop() frees the device).
        # This runs on the pynput Listener thread while a new hold recording can
        # be started on the GlobalHotKeys thread during the multi-second API
        # call below. A tail reset here would clobber that new session's
        # recording_source, leaving it unstoppable via the on_release gate;
        # clearing first means any later session sets its own source cleanly.
        self.recording_source = None

        # Restore previous system audio state (unmute if we muted it)
        self.audio_controller.restore_after_recording()

        audio_bytes = self.recorder.stop()

        if self.agent_mode_active:
            effective_mode = "agent"
        elif self.format_mode_active:
            effective_mode = "outline"
        else:
            effective_mode = self.mode

        if not audio_bytes:
            self.overlay.hide()
            log_warning("No audio captured")
            self.format_mode_active = False
            self.translate_mode_active = False
            self.agent_mode_active = False
            return

        if hasattr(self.overlay, "set_state"):
            self.overlay.set_state("transcribing")
        else:
            self.overlay.hide()

        from .api import process_audio_bytes
        from .history import _save_successful_history
        from .recovery import (
            _discard_failed_recording_candidate,
            _retain_failed_recording,
            _save_failed_recording_candidate,
        )

        failed_recording_path = _save_failed_recording_candidate(
            audio_bytes,
            effective_mode,
            self.processing_mode,
            self.translate_mode_active,
            self.save_failed_recordings,
            self.failed_recordings_dir,
            self.failed_recordings_retention_hours,
        )

        log_info(f"Audio captured ({'Translate' if self.translate_mode_active else 'Normal'}), sending to API...")

        result = process_audio_bytes(
            audio_bytes,
            effective_mode,
            self.translate_mode_active,
            self.api_key,
            self.processing_mode,
            run_agent_query=True,
            ghost=self.ghost_mode,
        )

        if not result["success"]:
            error = result.get("error") or "Transcription failed"
            log_error(f"Transcription failed: {error}")
            _retain_failed_recording(
                failed_recording_path,
                effective_mode,
                self.processing_mode,
                self.translate_mode_active,
                self.failed_recordings_retention_hours,
                error,
            )
            self.overlay.show_status("Saved for recovery", bg_color="#24486b")
            if failed_recording_path:
                log_info(f"Recording saved for recovery: {failed_recording_path}")
                log_info("Recover with: localflow-agent --recover")
            self.format_mode_active = False
            self.translate_mode_active = False
            self.agent_mode_active = False
            return

        _discard_failed_recording_candidate(failed_recording_path)

        if result.get("agent_failed"):
            self.overlay.show_status("Agent failed", bg_color="#7a2e2e")
        elif result.get("refine_failed"):
            log_warning("Refinement failed, using raw text")

        final_text = result["text"]
        if final_text:
            self.paste_handler.paste_text(final_text)
            self.overlay.hide()
            # Retain the returned text (NOT the audio) so a non-API loss can be
            # recovered later from the Recovery Console by copying saved text
            # without a new API call. The failed-recovery WAV candidate was
            # already discarded above; this history entry is text-only.
            _save_successful_history(
                final_text,
                effective_mode,
                self.processing_mode,
                self.translate_mode_active,
                self.save_history,
                self.history_dir,
                self.history_retention_hours,
            )
        else:
            self.overlay.hide()
            log_warning("Final text is empty, skipping paste")

        self.format_mode_active = False
        self.translate_mode_active = False
        self.agent_mode_active = False

    # ------------------------------------------------------------------
    # Translation toggle
    # ------------------------------------------------------------------

    def toggle_translation(self) -> None:
        """Toggle translation mode on/off with visual feedback.

        Switches the translate_mode flag which determines whether audio
        should be translated to English instead of just transcribed.
        Shows a brief visual notification via the overlay.

        Key Technologies/APIs:
            - RecordingOverlay: Visual feedback for mode toggle
            - threading.Thread: Background timer for auto-hide

        Returns:
            None
        """
        self.translate_mode_active = not self.translate_mode_active
        status = "ON 🌐" if self.translate_mode_active else "OFF"
        log_info(f"Translation mode: {status}")

        try:
            self.overlay.show()
            def hide_after_delay():
                time.sleep(1.5)
                if not self.recorder.is_recording():
                    self.overlay.hide()
            threading.Thread(target=hide_after_delay, daemon=True).start()
        except Exception as e:
            log_debug(f"Overlay notification failed: {e}")

    # ------------------------------------------------------------------
    # Highlight-to-TTS (Read highlighted text aloud via pill)
    # ------------------------------------------------------------------

    def read_selected_text(self, raw: bool = False) -> bool:
        """Copy highlighted text anywhere on desktop and speak it through the TTS pipeline."""
        try:
            selected_text = self.paste_handler.copy_selection().strip()
            if not selected_text:
                log_warning("No selected text found to read aloud")
                self.overlay.show_status("No selection", bg_color="#7a5a20", duration=1.0)
                return False
            log_info(f"Reading highlighted text ({len(selected_text)} chars)")
            self.tts_player.speak_text(selected_text, raw=raw, source_label="Selected text")
            return True
        except Exception as exc:
            log_error(f"Failed to read selected text: {exc}")
            self.overlay.show_status("TTS failed", bg_color="#7a2e2e")
            return False

    # ------------------------------------------------------------------
    # Selected-text formatting
    # ------------------------------------------------------------------

    def format_selected_text(self, format_target: Optional[str] = None) -> bool:
        """Format the current text selection and replace it at the cursor."""
        target = format_target or self.selection_format_default_target
        action_label = "Cleaning up selection" if target == "cleanup" else f"Formatting {target.upper()}..."
        success_label = "Cleaned up" if target == "cleanup" else "Formatted"
        if not self.selection_formatter_enabled:
            log_warning("Selected-text formatter is disabled")
            self.overlay.show_status("Formatter disabled", bg_color="#7a2e2e")
            return False

        try:
            selected_text = self.paste_handler.copy_selection().strip()
            if not selected_text:
                log_warning("No selected text found to format")
                self.overlay.show_status("No selection", bg_color="#7a5a20")
                return False

            from .api import _format_text

            self.overlay.show_status(action_label, bg_color="#24486b", duration=0)
            formatted_text = _format_text(selected_text, target, self.processing_mode)
            self.overlay.hide()
            pasted = self.paste_handler.paste_text(formatted_text)
            self.overlay.show_status(success_label, bg_color="#1f6a3c" if pasted else "#7a2e2e")
            return pasted
        except Exception as e:
            log_error(f"Failed to format selected text: {e}")
            self.overlay.show_status("Formatting failed", bg_color="#7a2e2e")
            return False

    def choose_format_target(self) -> Optional[str]:
        """Open a small chooser window for selected-text formatting."""
        try:
            import tkinter as tk
        except ImportError:
            log_error("Tkinter is not available for the format chooser")
            return None

        options = ["markdown", "cleanup", "json", "jsonl", "csv"]
        result = {"target": None}

        root = tk.Tk()
        root.title("Whispr Flow Format")
        root.attributes("-topmost", True)
        root.resizable(False, False)

        frame = tk.Frame(root, padx=16, pady=16)
        frame.pack()

        tk.Label(frame, text="Format selected text as:", anchor="w").pack(fill="x", pady=(0, 8))

        for option in options:
            tk.Button(
                frame,
                text=option.upper(),
                width=20,
                command=lambda value=option: (result.__setitem__("target", value), root.destroy()),
            ).pack(fill="x", pady=2)

        tk.Button(frame, text="Cancel", width=20, command=root.destroy).pack(fill="x", pady=(8, 0))
        root.mainloop()
        return result["target"]

    # ------------------------------------------------------------------
    # Hotkey listener setup (delegates to hotkeys module)
    # ------------------------------------------------------------------

    def _setup_hotkey_listener(self):
        """Configure global hotkey listeners for recording triggers.

        Delegates to the ``hotkeys.setup_hotkey_listener`` function,
        passing this agent instance so callbacks can access its state
        and methods without circular imports.
        """
        from .hotkeys import setup_hotkey_listener

        return setup_hotkey_listener(self)

    # ------------------------------------------------------------------
    # Main event loop
    # ------------------------------------------------------------------

    def run(
        self,
        *,
        boot_pill_proc: Optional[subprocess.Popen] = None,
        boot_started_at: Optional[float] = None,
        instance_guard: Optional[SingleInstanceGuard] = None,
    ) -> None:
        """Execute the main agent event loop.

        Starts the native tray icon, global hotkeys, and background audio
        warmers immediately in parallel with the pre-launched boot vortex,
        then transitions the vortex smoothly into the ready green phosphor
        pill + crystalline ready chime once armed.
        """
        set_windows_app_user_model_id()

        if instance_guard is None:
            instance_guard = SingleInstanceGuard()
            if not instance_guard.acquire():
                log_info("LocalFlow is already running (check your system tray).")
                notify_running_pill({"cmd": "state", "state": "ready", "duration_ms": 1350})
                if self.ready_sound_enabled and self.ready_sound_volume > 0.0:
                    t = play_ready_chime_async(delay_s=0.42, volume=self.ready_sound_volume)
                    t.join(timeout=1.6)
                return

        if not self.api_key:
            self.api_key = _ensure_api_key()

        adopted_boot_pill = False
        if boot_pill_proc is not None and hasattr(self.overlay, "adopt_process"):
            adopted_boot_pill = self.overlay.adopt_process(boot_pill_proc)

        pid_file = CONFIG_DIR / "agent.pid"
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            pid_file.write_text(str(os.getpid()), encoding="utf-8")
        except OSError:
            pass

        tray: Optional[WindowsTrayIcon] = None
        if sys.platform == "win32":
            def _request_quit() -> None:
                log_info("Quit requested from system tray.")
                self.running = False

            tray = WindowsTrayIcon(
                on_quit=_request_quit,
                on_pause_tts=self.tts_player.toggle_pause,
                on_stop_tts=self.tts_player.stop,
                on_open_recovery=lambda: _open_recovery_console(self, open_browser=True, background=True),
                hotkey_label=_pretty_hotkey(self.hotkey),
                tts_hotkey_label=_pretty_hotkey(self.tts_hotkey),
            )
            if tray.start():
                log_info("System tray icon active (click tray icon for color picker, autostart & quit)")

        listener = self._setup_hotkey_listener()

        # Warm up Core Audio (pycaw) on the exact serialized hotkey worker thread
        # (COM thread safety) and prewarm numpy/sounddevice + disk cleanup in parallel.
        from .hotkeys import _ensure_action_queue

        _ensure_action_queue(self).put(self.audio_controller.ensure_initialized)

        def _bg_housekeeping() -> None:
            prewarm_audio_stack()
            try:
                from .recovery import _cleanup_failed_recordings
                from .history import _cleanup_history

                _cleanup_failed_recordings(self.failed_recordings_dir, self.failed_recordings_retention_hours)
                _cleanup_history(self.history_dir, self.history_retention_hours)
            except Exception as exc:
                log_debug(f"Background cleanup skipped: {exc}")

        threading.Thread(target=_bg_housekeeping, name="localflow-prewarm", daemon=True).start()

        log_info("=" * 60)
        log_info("LocalFlow Desktop Agent")
        log_info("=" * 60)
        log_info(f"API: {CONFIG.api_url}")
        log_info(f"Hotkey (raw): {self.hotkey}")
        log_info(f"Hotkey (format): {self.format_hotkey}")
        log_info(f"Hotkey (translate): {self.translate_hotkey}")
        log_info(f"Hotkey (cleanup): {self.cleanup_hotkey}")
        log_info(f"Hotkey (selection format): {self.selection_format_hotkey}")
        log_info(f"Hotkey (toggle primary): {self.toggle_hotkey}")
        log_info(f"Hotkey (toggle secondary): {self.toggle_hotkey_secondary}")
        log_info(
            f"Hotkeys (TTS): read={self.tts_hotkey}  pause={self.tts_pause_hotkey}  "
            f"seek={self.tts_back_hotkey}/{self.tts_forward_hotkey} (±{self.tts_seek_step_seconds:g}s)  "
            f"skip={self.tts_skip_hotkey}"
        )
        log_info(f"Mode: {self.mode}")
        log_info(f"Processing: {self.processing_mode}")
        log_info("=" * 60)
        log_info(f"Listening for hotkey: {self.hotkey}")
        log_info(f"Translation toggle: {self.translate_hotkey} (currently {'ON' if self.translate_mode_active else 'OFF'})")
        log_info("Press the hotkey to start recording, release to stop and transcribe.")
        log_info("Press Ctrl+C to exit.")

        # Everything (tray + global hotkeys) is live! Let the compact booting
        # vortex spin briefly so DX12 init + spin reads smoothly, then seamlessly
        # morph into the emerald phosphor pill + crystalline ready ding.
        def _finish_ready_transition() -> None:
            if adopted_boot_pill and boot_started_at is not None:
                min_spin = 0.90
                remaining = min_spin - (time.monotonic() - boot_started_at)
                if remaining > 0.0:
                    time.sleep(remaining)
            if self.running and not self.recorder.is_recording():
                self.play_ready_signal(
                    duration_ms=1150 if adopted_boot_pill else 1450,
                    from_booting=adopted_boot_pill,
                )

        threading.Thread(target=_finish_ready_transition, name="localflow-ready-signal", daemon=True).start()

        try:
            while self.running:
                time.sleep(0.1)
        except KeyboardInterrupt:
            log_info("\nShutting down...")
        finally:
            self.running = False
            if tray is not None:
                tray.stop()
            listener.stop()
            self.tts_player.stop(hide_pill=False)
            if hasattr(self.overlay, "stop"):
                self.overlay.stop()
            try:
                if pid_file.is_file() and pid_file.read_text(encoding="utf-8").strip() == str(os.getpid()):
                    pid_file.unlink(missing_ok=True)
            except OSError:
                pass
            instance_guard.release()
            log_info("Agent stopped")


# ============================================
# CLI HELPERS
# ============================================


def check_dependencies() -> None:
    """Verify required Python packages are installed using fast `find_spec` (<2 ms).

    Avoids eagerly importing heavy packages (`numpy`, `sounddevice`, `pyautogui`,
    `requests`) on desktop startup while still giving a clean error if anything
    is missing from the environment.
    """
    required = ("numpy", "sounddevice", "pyperclip", "pyautogui", "pynput", "requests")
    missing = [mod for mod in required if importlib.util.find_spec(mod) is None]

    if missing:
        print("Missing dependencies:")
        for dep in missing:
            print(f"  - {dep}")
        print("\nInstall with:")
        print(f"  pip install {' '.join(missing)}")
        sys.exit(1)


def _open_in_browser(html_path: Path) -> None:
    """Open an HTML file in the user's default browser.

    On Windows, ``os.startfile`` is used because it is synchronous (the shell
    launches the registered handler before returning) and works reliably from a
    transient child process — ``webbrowser.open`` spawns a detached helper that
    can be lost if the parent exits quickly. On macOS/Linux we fall back to the
    standard ``webbrowser`` module.
    """
    path_str = str(html_path)
    try:
        if sys.platform == "win32":
            os.startfile(path_str)  # type: ignore[attr-defined]
        else:
            webbrowser.open(f"file:///{path_str.replace(os.sep, '/')}")
    except Exception as e:
        log_warning(f"Could not open recovery console in browser: {e}")
        print(f"Open manually: {path_str}")


def _run_list_failed_recordings(agent: LocalFlowAgent) -> None:
    """Print retained failed recordings newest-first to stdout."""
    from .recovery import _enumerate_failed_recordings
    from .recovery_console import _format_age_short

    entries = _enumerate_failed_recordings(agent.failed_recordings_dir)
    if not entries:
        print("No retained failed recordings.")
        print(f"Directory: {agent.failed_recordings_dir}")
        return

    print(f"Retained failed recordings ({len(entries)}):")
    print(f"Directory: {agent.failed_recordings_dir}")
    print("-" * 60)
    for e in entries:
        status = "RECOVERED" if e["recovered"] else e["status"].upper()
        translate_tag = " [translated]" if e["translate"] else ""
        print(f"  {status:10}  {_format_age_short(e['age_hours']):>6} ago  [{e['mode']}]{translate_tag}")
        print(f"    {e['path']}")
        if e["error"]:
            err = e["error"]
            if len(err) > 120:
                err = err[:117] + "..."
            print(f"    error: {err}")
        if not e["recovered"]:
            print(f"    retry: localflow-agent --retry-failed-recording \"{e['path']}\"")
    print("-" * 60)


def _print_retry_result(result: dict) -> None:
    """Pretty-print the outcome of a failed-recording retry."""
    if result.get("success"):
        print("Recovery succeeded.")
        print(f"  Source:    {result.get('wav_path')}")
        print(f"  Transcript saved to: {result.get('transcript_path')}")
        if result.get("agent_query_replayed"):
            print("  Agent web-search query was replayed.")
        else:
            print("  Recovered text copied to clipboard. (Agent-mode recordings transcribe only by default.)")
        text = result.get("text", "")
        preview = text if len(text) <= 200 else text[:197] + "..."
        print(f"  Preview:   {preview!r}")
    else:
        err = result.get("error") or "Unknown error"
        print(f"Recovery failed: {err}")
        if result.get("wav_path"):
            print(f"  Source: {result.get('wav_path')}")


def _run_list_history(agent: LocalFlowAgent) -> None:
    """Print saved successful transcripts newest-first to stdout.

    Successful entries never need an API call to recover: the text already
    exists on disk. This listing mirrors ``--list-failed-recordings`` so the
    user can find the right ``--replay-history`` target.
    """
    from .history import _enumerate_history
    from .recovery_console import _format_age_short

    entries = _enumerate_history(agent.history_dir)
    if not entries:
        print("No saved successful transcripts.")
        print(f"Directory: {agent.history_dir}")
        return

    print(f"Saved successful transcripts ({len(entries)}):")
    print(f"Directory: {agent.history_dir}")
    print("-" * 60)
    for e in entries:
        translate_tag = " [translated]" if e["translate"] else ""
        print(f"  {_format_age_short(e['age_hours']):>6} ago  [{e['mode']}]{translate_tag}  {e.get('chars', 0)} chars")
        print(f"    {e['txt_path']}")
        preview = e.get("text", "")
        preview = preview if len(preview) <= 120 else preview[:117] + "..."
        preview_flat = " ".join(preview.split())
        print(f"    text: {preview_flat!r}")
        print(f"    copy: localflow-agent --replay-history \"{e['txt_path']}\"")
    print("-" * 60)


def _print_replay_result(result: dict) -> None:
    """Pretty-print the outcome of a ``--replay-history`` copy/paste.

    Emphasises that no API call was made: the saved text was read from disk
    and delivered to the clipboard (or pasted).
    """
    if result.get("success"):
        action = "Pasted" if result.get("pasted") else "Copied to clipboard"
        print(f"Saved transcript {action.lower()} (no API call).")
        print(f"  Source: {result.get('txt_path')}")
        text = result.get("text", "")
        preview = text if len(text) <= 200 else text[:197] + "..."
        print(f"  Preview: {preview!r}")
    else:
        err = result.get("error") or "Unknown error"
        print(f"Replay failed: {err}")
        if result.get("txt_path"):
            print(f"  Source: {result.get('txt_path')}")


# ============================================
# MAIN ENTRY POINTS (used by pyproject.toml)
# ============================================


def _open_recovery_console(
    agent: LocalFlowAgent,
    open_browser: bool = True,
    background: bool = False,
) -> Path:
    """Generate the local Recovery & History Console HTML and serve it for Explorer actions."""
    from .history import _enumerate_history
    from .recovery import _enumerate_failed_recordings
    from .recovery_console import generate_recovery_console, serve_recovery_console

    failed_entries = _enumerate_failed_recordings(agent.failed_recordings_dir)
    history_entries = _enumerate_history(agent.history_dir)
    html_path = generate_recovery_console(
        failed_entries,
        history_entries,
        failed_dir=agent.failed_recordings_dir,
        history_dir=agent.history_dir,
        failed_retention_hours=agent.failed_recordings_retention_hours,
        history_retention_hours=agent.history_retention_hours,
    )
    print(f"Recovery console written to: {html_path}")
    print(
        f"  Failed: {len(failed_entries)} (retry re-runs the API)  |  "
        f"Successful: {len(history_entries)} (copy saved text, no API call)"
    )
    if open_browser:
        if background:
            threading.Thread(
                target=serve_recovery_console,
                kwargs={
                    "html_path": html_path,
                    "failed_dir": agent.failed_recordings_dir,
                    "history_dir": agent.history_dir,
                    "open_browser": True,
                    "auto_close_on_tab_exit": True,
                },
                name="localflow-recovery-ui",
                daemon=True,
            ).start()
        else:
            serve_recovery_console(
                html_path=html_path,
                failed_dir=agent.failed_recordings_dir,
                history_dir=agent.history_dir,
                open_browser=True,
                auto_close_on_tab_exit=True,
            )
    return html_path


def _redirect_gui_streams() -> None:
    """Redirect stdout/stderr to ~/.localflow/agent.log when launched windowlessly."""
    # Under a Windows GUI-subsystem launcher (`localflow.exe` / `pythonw.exe`),
    # stdout/stderr are either None or an invalid/non-TTY handle. Always attach
    # them to ~/.localflow/agent.log so diagnostics and errors are preserved.
    needs_redirect = (
        sys.stdout is None
        or sys.stderr is None
        or (sys.platform == "win32" and not getattr(sys.stdout, "isatty", lambda: False)())
    )
    if not needs_redirect:
        return
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        log_fh = open(CONFIG_DIR / "agent.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = log_fh
        sys.stderr = log_fh
    except OSError:
        devnull = open(os.devnull, "w", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = devnull
        if sys.stderr is None:
            sys.stderr = devnull


def _ancestor_pids() -> set[int]:
    """Return this process's PID plus all ancestor PIDs (including uv shims)."""
    pids = {os.getpid(), os.getppid()}
    try:
        import psutil  # installed on Windows via pycaw

        for parent in psutil.Process(os.getpid()).parents():
            pids.add(parent.pid)
    except Exception:
        pass
    return pids


def _stop_background_agent() -> None:
    """Stop any running background LocalFlow desktop/CLI agent and pill process."""
    exclude_pids = _ancestor_pids()
    stopped_any = False
    pid_file = CONFIG_DIR / "agent.pid"

    # First try graceful shutdown via the Windows tray host so the tray icon
    # is cleanly removed via NIM_DELETE (no lingering ghost icon in the taskbar).
    graceful_clean = False
    if sys.platform == "win32" and request_graceful_tray_shutdown():
        stopped_any = True
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline:
            probe = SingleInstanceGuard()
            if probe.acquire():
                probe.release()
                graceful_clean = True
                break
            time.sleep(0.1)

    # Ask any remaining GPU pill to exit cleanly.
    notify_running_pill({"cmd": "quit"})

    if not graceful_clean and pid_file.is_file():
        try:
            saved_pid = int(pid_file.read_text(encoding="utf-8").strip())
            if saved_pid and saved_pid not in exclude_pids:
                if sys.platform == "win32":
                    res = subprocess.run(
                        ["taskkill", "/PID", str(saved_pid), "/T", "/F"],
                        capture_output=True,
                        text=True,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                    if res.returncode == 0:
                        stopped_any = True
                else:
                    import signal
                    os.kill(saved_pid, signal.SIGTERM)
                    stopped_any = True
        except Exception:
            pass
        finally:
            pid_file.unlink(missing_ok=True)

    try:
        if sys.platform == "win32":
            target_names = (
                {"localflow-pill.exe"}
                if graceful_clean
                else {"localflow.exe", "localflow-agent.exe", "localflow-pill.exe"}
            )
            used_psutil = False
            try:
                import psutil

                used_psutil = True
                for proc in psutil.process_iter(["pid", "name"]):
                    pid = proc.info.get("pid")
                    name = (proc.info.get("name") or "").lower()
                    if pid in exclude_pids or name not in target_names:
                        continue
                    try:
                        proc.kill()
                        stopped_any = True
                    except Exception:
                        pass
            except ImportError:
                pass

            if not used_psutil:
                fi_args: list[str] = []
                for pid in sorted(exclude_pids):
                    fi_args.extend(["/FI", f"PID ne {pid}"])
                for image in sorted(target_names):
                    res = subprocess.run(
                        ["taskkill", *fi_args, "/IM", image, "/F"],
                        capture_output=True,
                        text=True,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                    if res.returncode == 0 and "SUCCESS" in (res.stdout or ""):
                        stopped_any = True
        else:
            for pattern in ("localflow-agent", "localflow-pill"):
                res = subprocess.run(["pkill", "-f", pattern], capture_output=True, text=True)
                if res.returncode == 0:
                    stopped_any = True
    except FileNotFoundError:
        pass

    if stopped_any:
        print("LocalFlow agent stopped.")
    else:
        print("No running LocalFlow agent found.")


def _pretty_hotkey(hk: str) -> str:
    """Format a hotkey string for display: 'alt+l' -> 'Alt+L'."""
    return "+".join(p.strip().capitalize() for p in hk.split("+"))


def _print_diagnostics() -> None:
    """Print install + environment diagnostics and exit. Used by --diag.

    Helps users verify the agent is wired up correctly before they rely on
    it. Reports Python version, platform, LocalFlow install location,
    config file, log file, dependency importability, and (on Windows) the
    default audio input device.
    """
    import platform
    import shutil
    import subprocess

    print("LocalFlow agent diagnostics")
    print("=" * 50)
    print(f"  Python:        {sys.version.split()[0]} ({sys.executable})")
    print(f"  Platform:      {platform.platform()}")
    gui_exe, _ = find_gui_launcher()
    print(f"  localflow-agent: {shutil.which('localflow-agent') or 'NOT FOUND in PATH'}")
    print(f"  localflow (GUI): {gui_exe}")
    print(f"  localflow-pill:  {find_pill_binary() or 'NOT BUILT (fallback Tk overlay)'}")
    print(f"  Desktop app:   {'INSTALLED (Start Menu / launcher)' if is_desktop_app_installed() else 'not installed (run --install-app)'}")
    print(f"  Autostart:     {'ENABLED' if is_autostart_enabled() else 'off (enable via tray or --autostart on)'}")
    print(f"  Config file:   {os.path.expanduser('~/.localflow/config.json')}")
    print(f"  Log file:      {os.path.expanduser('~/.localflow/agent.log')}")
    print(f"  Failed dir:    {os.path.expanduser('~/.localflow/failed-recordings')}")
    print(f"  History dir:   {os.path.expanduser('~/.localflow/history')}")
    print()

    # Dependency imports
    print("Dependencies:")
    deps = ["pynput", "sounddevice", "numpy", "requests", "pyperclip", "pyautogui"]
    if sys.platform == "win32":
        deps.extend(["pycaw", "comtypes"])
    for mod in deps:
        try:
            __import__(mod)
            print(f"  [OK]    {mod}")
        except ImportError as e:
            print(f"  [MISS]  {mod}: {e}")
        except Exception as e:
            # On headless/SSH Linux without $DISPLAY, pyautogui/pynput raise KeyError/DisplayError.
            installed = importlib.util.find_spec(mod) is not None
            tag = "[WARN]" if installed else "[MISS]"
            print(f"  {tag}  {mod}: {e}")
    print()

    # Optional: voiceuse / agent_bridge
    try:
        import voiceuse  # noqa: F401
        print("  [OK]    voiceuse (agent mode available)")
    except ImportError:
        print("  [skip]  voiceuse (agent mode disabled)")
    print()

    # Wake-word / clap activation status
    print("Wake-word activation:")
    print(f"  wake_word_enabled:    {CONFIG.wake_word_enabled}")
    print(f"  wake_word_start_mode: {CONFIG.wake_word_start_mode}")
    print(f"  wake_word_stop_mode:  {CONFIG.wake_word_stop_mode}")
    print(f"  dictation phrase:     {CONFIG.wake_word_dictation_phrase!r}")
    print(f"  agent phrase:         {CONFIG.wake_word_agent_phrase!r}")
    print(f"  stop phrase:          {CONFIG.wake_word_stop_phrase!r}")
    print(f"  timeout (s):          {CONFIG.wake_word_timeout_seconds}")
    print(f"  clap_enabled:         {CONFIG.clap_enabled}")
    print(f"  clap threshold (dBFS):{CONFIG.clap_threshold_db}")
    print(f"  clap window (ms):     {CONFIG.clap_window_ms}")
    try:
        import openwakeword  # noqa: F401
        print("  [OK]    openwakeword installed")
    except ImportError:
        print("  [skip]  openwakeword (install with: pip install localflow-agent[wake])")
    print()

    # Audio device
    try:
        import sounddevice as sd
        print("Audio input devices:")
        for idx, dev in enumerate(sd.query_devices()):
            if dev.get("max_input_channels", 0) > 0:
                marker = "  <-- default" if idx == sd.default.device[0] else ""
                print(f"  [{idx}] {dev['name']} (inputs={dev['max_input_channels']}){marker}")
    except Exception as e:
        print(f"  Could not query audio devices: {e}")
    print()

    # Background process check (Windows)
    if sys.platform == "win32":
        try:
            running_lines = []
            for img in ("localflow.exe", "localflow-agent.exe", "localflow-pill.exe"):
                result = subprocess.run(
                    ["tasklist", "/FI", f"IMAGENAME eq {img}"],
                    capture_output=True, text=True,
                )
                for line in result.stdout.splitlines():
                    if img.lower() in line.lower():
                        running_lines.append(line.strip())
            if running_lines:
                print("Background agent: RUNNING")
                for line in running_lines:
                    print(f"  {line}")
            else:
                print("Background agent: NOT RUNNING")
        except Exception as e:
            print(f"  Could not check background process: {e}")
    print()
    print("If hotkeys aren't firing, see ~/.localflow/agent.log for the")
    print("most recent error. Also try `localflow-agent --foreground` to")
    print("see the live event loop output.")
    print()


def _print_background_banner(agent: "LocalFlowAgent") -> None:
    """Print hotkey summary before detaching to background."""
    config_path = os.path.expanduser("~/.localflow/config.json")

    # Check if voice agent mode is available
    try:
        from localflow_agent.agent_bridge import is_available as _agent_available
        agent_installed = _agent_available()
    except Exception:
        agent_installed = False

    print()
    print("  LocalFlow agent is running in the background.")
    print()
    print("  Hold a hotkey, speak, release to paste:")
    print()
    print(f"    {_pretty_hotkey(agent.hotkey):<16} Raw dictation (fastest)")

    hotkey_info = [
        ("format_hotkey", "Format mode (outlines, lists)"),
        ("translate_hotkey", "Translation toggle"),
        ("toggle_hotkey", "Toggle dictation mode"),
        ("tts_hotkey", "Read highlighted text aloud (TTS)"),
        ("tts_pause_hotkey", "Pause / resume speech"),
    ]
    for attr, label in hotkey_info:
        hk = getattr(agent, attr, None)
        if hk:
            print(f"    {_pretty_hotkey(hk):<16} {label}")

    # Agent mode hotkey
    agent_hk = getattr(agent, "agent_hotkey", None)
    if agent_hk:
        if agent_installed:
            print(f"    {_pretty_hotkey(agent_hk):<16} Voice agent (control your computer)")
        else:
            print(f"    {_pretty_hotkey(agent_hk):<16} Voice agent (not installed)")

    print()
    if sys.platform == "win32":
        print("  Look for the LocalFlow icon in your Windows System Tray (or Start Menu).")
        print()
    print(f"  To change hotkeys, edit:")
    print(f"    {config_path}")
    print()

    if not agent_installed:
        print("  Voice agent mode available! Control your computer by voice.")
        print("  Install: pip install localflow-agent[agent]")
        print()

    print("  Color picker:   localflow-agent --color-picker")
    print("  To stop:        localflow-agent --stop  (or Quit from system tray)")
    print("  For debugging:  localflow-agent --foreground")
    print()


def _launch_in_background() -> None:
    """Re-launch the agent with --foreground as a hidden background process.

    On Windows, uses ``Start-Process -WindowStyle Hidden`` via PowerShell,
    matching the proven approach from whispr-flow.ps1. No console window
    is created, and closing the parent terminal does not kill the agent.

    On macOS/Linux, uses ``nohup ... &`` via shell, matching whispr-flow.sh.
    The agent survives the parent shell via SIGHUP ignore + background fork.
    """
    import subprocess
    import shlex

    log_dir = os.path.expanduser("~/.localflow")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "agent.log")

    # Build the child command. Append --foreground so the child runs the
    # event loop instead of recursing into background detach.
    # On Windows, use the bare command name "localflow-agent" (not the full
    # exe path) so PowerShell PATH resolution finds it, same as whispr-flow.ps1.
    # The full path with backslashes breaks nested PowerShell quoting.
    extra_args = [a for a in sys.argv[1:] if a not in ("--stop",)]

    if sys.platform == "win32":
        # Prefer the windowless GUI launcher (`localflow.exe` or `pythonw.exe`)
        # directly — instant startup, zero PowerShell overhead, zero console flash.
        gui_exe, prefix_args = find_gui_launcher()
        if gui_exe.lower().endswith(("localflow.exe", "pythonw.exe")):
            cmd = [gui_exe, *prefix_args, *extra_args]
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                creationflags=(
                    subprocess.CREATE_NO_WINDOW
                    | subprocess.DETACHED_PROCESS
                    | subprocess.CREATE_NEW_PROCESS_GROUP
                ),
            )
            return

        # Fallback if neither localflow.exe nor pythonw.exe was found.
        child_cmd_str = "localflow-agent --foreground"
        if extra_args:
            child_cmd_str += " " + " ".join(extra_args)
        ps_script = (
            f"Start-Process powershell "
            f"-ArgumentList @('-NoProfile','-Command','{child_cmd_str}') "
            f"-WindowStyle Hidden"
        )
        subprocess.Popen(
            ["powershell", "-NoProfile", "-Command", ps_script],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
    else:
        # macOS / Linux: nohup + background, same as whispr-flow.sh
        child_cmd_parts = ["localflow-agent"] + extra_args + ["--foreground"]
        full_cmd = "nohup " + " ".join(shlex.quote(p) for p in child_cmd_parts) \
            + f" >> '{log_path}' 2>&1 &"
        subprocess.Popen(
            full_cmd,
            shell=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )



def _run_wake_word_listener() -> None:
    """Run the always-listening wake-word + clap listener.

    Constructs a LocalFlowAgent (without registering its hotkeys — we
    drive _start_recording / _stop_recording directly from the
    WakeListener callbacks) and wires its on_start / on_stop to the
    listener's signals. The agent's full pipeline is reused as-is:
    overlay, audio controller, failed-recording lifecycle, API call,
    paste, history save.

    To stop: press Ctrl+C in this terminal, or run
    `localflow-agent --stop` from another terminal (the latter only
    works if the agent is also installed as a background service,
    which --wake-word is not — so use Ctrl+C).
    """
    from .config import log_error, log_info
    from .wake_listener import WakeListener

    agent = LocalFlowAgent()

    def on_start(mode: str) -> None:
        agent_mode = (mode == "agent")
        try:
            agent._start_recording(agent_mode=agent_mode, source="wake_word")
        except Exception as exc:
            log_error(f"WakeListener on_start failed: {exc}")

    def on_stop() -> None:
        # Only stop if WE started a recording. The hotkey path is
        # disabled in this subcommand (we never call agent.run()) so
        # recording_source is guaranteed to be "wake_word" or None.
        if agent.recording_source != "wake_word":
            return
        try:
            agent._stop_recording()
        except Exception as exc:
            log_error(f"WakeListener on_stop failed: {exc}")

    listener = WakeListener(on_start=on_start, on_stop=on_stop)

    if not listener.start():
        log_error(
            "Failed to start wake-word listener. Check config and run "
            "`localflow-agent --diag` for details."
        )
        sys.exit(1)

    print()
    print("  LocalFlow wake-word listener is running.")
    print(f"    Start: {listener._start_mode}   Stop: {listener._stop_mode}   Timeout: {listener._timeout_s}s")
    print()
    print("  To stop:  Ctrl+C in this terminal")
    print()

    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        listener.stop()
        log_info("Wake-word listener shut down.")


def main() -> None:
    """Application entry point.

    Performs dependency verification and launches the LocalFlowAgent.
    This is the standard entry point when running the agent.
    Referenced by ``pyproject.toml`` console_scripts as
    ``localflow-agent = "localflow_agent:main"``.

    Key Technologies/APIs:
        - check_dependencies: Pre-flight dependency verification
        - LocalFlowAgent: Main application controller
        - LocalFlowAgent.run(): Blocking event loop execution

    Returns:
        None: This function blocks during agent operation.

    Example:
        $ localflow-agent
        # Agent starts and runs until interrupted
    """
    parser = argparse.ArgumentParser(description="LocalFlow desktop agent")
    parser.add_argument(
        "--format-selection",
        action="store_true",
        help="Format the currently selected text instead of running the agent loop",
    )
    parser.add_argument(
        "--choose-format",
        action="store_true",
        help="Show a chooser window for the selected-text formatter",
    )
    parser.add_argument(
        "--format-target",
        choices=["markdown", "json", "jsonl", "csv"],
        help="Explicit output target for --format-selection",
    )
    parser.add_argument(
        "--recover",
        action="store_true",
        help="Generate and open the local Recovery Console (recovery.html): Failed tab (retry needs an API call) and Successful tab (copy saved text, no API call)",
    )
    parser.add_argument(
        "--list-failed-recordings",
        action="store_true",
        help="Print retained failed recordings newest-first and exit",
    )
    parser.add_argument(
        "--list-history",
        action="store_true",
        help="Print saved successful transcripts newest-first and exit",
    )
    parser.add_argument(
        "--retry-latest-failed",
        action="store_true",
        help="Retry transcription of the newest unrecovered failed recording",
    )
    parser.add_argument(
        "--retry-failed-recording",
        metavar="PATH",
        help="Retry transcription of a specific failed recording WAV path",
    )
    parser.add_argument(
        "--replay-history",
        metavar="PATH",
        help="Copy (or paste, with --paste) a saved successful transcript to the cursor WITHOUT an API call",
    )
    parser.add_argument(
        "--paste",
        action="store_true",
        help="With a retry, paste the recovered text at the cursor instead of copying to the clipboard",
    )
    parser.add_argument(
        "--retry-agent-query",
        action="store_true",
        help="When retrying an agent-mode recording, also replay the web-search voice agent query",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="With --recover, generate the console but do not open it in a browser",
    )
    parser.add_argument(
        "--foreground",
        action="store_true",
        help="Run in the foreground (blocks terminal, shows logs). Default is background.",
    )
    parser.add_argument(
        "--ghost",
        action="store_true",
        help="Ghost mode: suppress TTS for agent responses (Alt+A). The agent's text response is still pasted at the cursor and saved to transcript history (viewable via --recover), but no audio is played.",
    )
    parser.add_argument(
        "--stop",
        action="store_true",
        help="Stop a running background agent.",
    )
    parser.add_argument(
        "--diag",
        action="store_true",
        help="Print diagnostic info (Python, platform, paths, deps, hotkeys, audio device) and exit. Use this to verify the install is wired up correctly.",
    )
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Run the first-run setup wizard: prompts for your Groq API key, offers to install the voice-agent extra, and validates that everything is wired up. Idempotent — safe to re-run.",
    )
    parser.add_argument(
        "--wake-word",
        action="store_true",
        help="Run the wake-word / clap listener (hands-free dictation activation). "
             "Configure phrases and toggles via ~/.localflow/config.json or `localflow-agent --setup`.",
    )
    parser.add_argument(
        "--color-picker",
        "--pill-colors",
        dest="color_picker",
        action="store_true",
        help="Open the local HTML pill color & chord customizer (saves to ~/.localflow/pill-theme.json and updates the live pill).",
    )
    parser.add_argument(
        "--read-selection",
        action="store_true",
        help="Read the currently highlighted text aloud through the TTS pipeline and exit.",
    )
    parser.add_argument(
        "--pill-demo",
        action="store_true",
        help="Launch the native GPU shader pill in demo mode cycling through states (hover during TTS to test the timeline scrubber).",
    )
    parser.add_argument(
        "--desktop",
        action="store_true",
        help="Run directly as a windowless desktop app with system tray (used by the Start Menu / `localflow` GUI launcher).",
    )
    parser.add_argument(
        "--install-app",
        action="store_true",
        help="Install OS-native Start Menu / desktop launcher shortcuts and app icon, then exit.",
    )
    parser.add_argument(
        "--uninstall-app",
        action="store_true",
        help="Remove Start Menu / desktop launcher shortcuts and autostart registration, then exit.",
    )
    parser.add_argument(
        "--autostart",
        choices=["on", "off"],
        help="Enable or disable automatic LocalFlow launch when you sign in.",
    )
    parser.add_argument(
        "--no-install-app",
        action="store_true",
        help="Skip automatic first-run Start Menu / desktop shortcut registration.",
    )
    args = parser.parse_args()

    if args.install_app:
        res = install_desktop_app(
            autostart=(True if args.autostart == "on" else False if args.autostart == "off" else None)
        )
        print(f"LocalFlow desktop app installed ({res['platform']}):")
        for item in res.get("created") or []:
            print(f"  + {item}")
        if res.get("icon"):
            print(f"  icon: {res['icon']}")
        if res.get("autostart"):
            state_lbl = "enabled" if res["autostart"].get("enabled") else "disabled"
            print(f"  autostart: {state_lbl} ({res['autostart'].get('path')})")
        sys.exit(0)

    if args.uninstall_app:
        res = uninstall_desktop_app()
        if res.get("removed"):
            print("Removed LocalFlow desktop integration:")
            for item in res["removed"]:
                print(f"  - {item}")
        else:
            print("No LocalFlow desktop shortcuts found.")
        sys.exit(0)

    if args.autostart is not None:
        enabled = args.autostart == "on"
        res = set_autostart(enabled)
        print(f"Start on login {'enabled' if enabled else 'disabled'}: {res['path']}")
        sys.exit(0)

    if args.color_picker:
        from .pill_customizer import run_color_picker

        run_color_picker(
            open_browser=not args.no_open,
            auto_close_on_tab_exit=bool(args.desktop or sys.stdin is None),
        )
        sys.exit(0)

    if args.pill_demo:
        pill_bin = find_pill_binary()
        if not pill_bin:
            print("localflow-pill binary not found. Build it with: cd pill && cargo build --release")
            sys.exit(1)
        run_kwargs: dict = {"check": False}
        if sys.platform == "win32" and (args.desktop or sys.stdin is None):
            run_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        subprocess.run([str(pill_bin), "--demo"], **run_kwargs)
        sys.exit(0)

    if args.stop:
        _stop_background_agent()
        sys.exit(0)

    if args.diag:
        _print_diagnostics()
        sys.exit(0)

    check_dependencies()

    if args.setup:
        from .setup_wizard import _run_setup_wizard

        if not args.no_install_app:
            ensure_desktop_app_installed()
        _run_setup_wizard()
        sys.exit(0)

    if args.wake_word:
        _run_wake_word_listener()
        return

    agent = LocalFlowAgent()

    if args.recover:
        _open_recovery_console(agent, open_browser=not args.no_open)
        sys.exit(0)

    if args.list_failed_recordings:
        _run_list_failed_recordings(agent)
        sys.exit(0)

    if args.list_history:
        _run_list_history(agent)
        sys.exit(0)

    if args.replay_history:
        from .history import _replay_history

        # No API key required: the text is already on disk.
        result = _replay_history(Path(args.replay_history), paste=args.paste, paste_handler=agent.paste_handler)
        _print_replay_result(result)
        sys.exit(0 if result.get("success") else 1)

    if args.retry_latest_failed or args.retry_failed_recording:
        from .recovery import _retry_failed_recording, _retry_latest_failed

        if not agent.api_key:
            agent.api_key = _ensure_api_key()
        if args.retry_failed_recording:
            result = _retry_failed_recording(
                Path(args.retry_failed_recording),
                paste=args.paste,
                replay_agent=args.retry_agent_query,
                api_key=agent.api_key,
                processing_mode=agent.processing_mode,
                paste_handler=agent.paste_handler,
            )
        else:
            result = _retry_latest_failed(
                agent.failed_recordings_dir,
                paste=args.paste,
                replay_agent=args.retry_agent_query,
                api_key=agent.api_key,
                processing_mode=agent.processing_mode,
                paste_handler=agent.paste_handler,
            )
        _print_retry_result(result)
        sys.exit(0 if result.get("success") else 1)

    if args.read_selection:
        ok = agent.read_selected_text()
        if ok:
            # Wait for background synthesis + playback to complete before exiting.
            time.sleep(0.4)
            while agent.tts_player.is_active or agent.overlay._last_state in ("refining", "speaking", "paused"):
                time.sleep(0.15)
        agent.overlay.stop()
        sys.exit(0 if ok else 1)

    if args.format_selection:
        target = args.format_target
        if args.choose_format:
            target = agent.choose_format_target()
        if not target:
            sys.exit(1)
        sys.exit(0 if agent.format_selected_text(target) else 1)

    if args.ghost:
        agent.ghost_mode = True

    if not args.no_install_app:
        ensure_desktop_app_installed()

    if args.desktop or args.foreground:
        boot_proc = getattr(main, "_boot_pill_proc", None)
        boot_t0 = getattr(main, "_boot_started_at", None)
        guard = getattr(main, "_boot_instance_guard", None)
        main._boot_pill_proc = None  # type: ignore[attr-defined]
        main._boot_started_at = None  # type: ignore[attr-defined]
        main._boot_instance_guard = None  # type: ignore[attr-defined]
        agent.run(boot_pill_proc=boot_proc, boot_started_at=boot_t0, instance_guard=guard)
        return

    # Check if another instance is already active before spawning a detached child.
    probe = SingleInstanceGuard()
    if not probe.acquire():
        print("LocalFlow is already running (check your system tray). Run `localflow-agent --stop` to stop it.")
        notify_running_pill({"cmd": "state", "state": "ready", "duration_ms": 1350})
        sys.exit(0)
    probe.release()

    _print_background_banner(agent)
    _launch_in_background()
    sys.exit(0)


_NON_AGENT_FLAGS = {
    "--stop",
    "--color-picker",
    "--pill-colors",
    "--recover",
    "--pill-demo",
    "--install-app",
    "--uninstall-app",
    "--autostart",
    "--diag",
    "--setup",
    "--wake-word",
    "--read-selection",
    "--format-selection",
    "--list-failed-recordings",
    "--list-history",
    "--replay-history",
    "--retry-latest-failed",
    "--retry-failed-recording",
    "-h",
    "--help",
}


def desktop_main() -> None:
    """GUI-script entry point for the windowless ``localflow`` desktop app.

    Referenced by ``pyproject.toml`` under ``[project.gui-scripts]`` as
    ``localflow = "localflow_agent:desktop_main"``. On Windows, Python packaging
    tools emit a native GUI-subsystem ``localflow.exe`` (no console window flash).
    """
    _redirect_gui_streams()
    set_windows_app_user_model_id()
    argv = list(sys.argv[1:])

    # If launching the main desktop agent, immediately acquire the single-instance
    # guard and spawn `localflow-pill --booting` in parallel BEFORE initializing
    # Python subsystems, so the compact optical vortex appears right away!
    is_agent_launch = not any(a in _NON_AGENT_FLAGS for a in argv)
    if is_agent_launch:
        guard = SingleInstanceGuard()
        if not guard.acquire():
            log_info("LocalFlow is already running (check your system tray).")
            notify_running_pill({"cmd": "state", "state": "ready", "duration_ms": 1350})
            if CONFIG.ready_sound_enabled and CONFIG.ready_sound_volume > 0.0:
                t = play_ready_chime_async(delay_s=0.38, volume=CONFIG.ready_sound_volume)
                t.join(timeout=1.4)
            return
        main._boot_instance_guard = guard  # type: ignore[attr-defined]
        main._boot_started_at = time.monotonic()  # type: ignore[attr-defined]
        main._boot_pill_proc = prelaunch_booting_pill()  # type: ignore[attr-defined]

    if "--desktop" not in argv:
        argv.insert(0, "--desktop")
    sys.argv = [sys.argv[0] if sys.argv else "localflow"] + argv
    main()


def recover_main() -> None:
    """Console-script entry point for the ``localflow-recover`` command.

    Equivalent to running ``localflow-agent --recover``. Defined separately so
    it can be wired up as its own ``[project.scripts]`` entry point.
    Referenced by ``pyproject.toml`` as
    ``localflow-recover = "localflow_agent:recover_main"``.
    """
    sys.argv = [sys.argv[0] if sys.argv else "localflow-recover"] + ["--recover"] + sys.argv[1:]
    main()


if __name__ == "__main__":
    main()
