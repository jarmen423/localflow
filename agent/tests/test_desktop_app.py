"""Unit tests for LocalFlow native desktop app integration, tray host, and CLI entrypoints."""

from __future__ import annotations

import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import localflow_agent
from localflow_agent.desktop_app import (
    ASSETS_DIR,
    autostart_entry_path,
    ensure_icon_files,
    install_desktop_app,
    is_autostart_enabled,
    is_desktop_app_installed,
    set_autostart,
    uninstall_desktop_app,
    windows_start_menu_paths,
)
from localflow_agent.tray_icon import SingleInstanceGuard


class TestDesktopAppIntegration(unittest.TestCase):
    def test_bundled_icon_assets_and_copy(self) -> None:
        self.assertTrue((ASSETS_DIR / "localflow.ico").is_file())
        self.assertTrue((ASSETS_DIR / "localflow.png").is_file())

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            copied = ensure_icon_files(dest)
            self.assertEqual(copied["ico"], dest / "localflow.ico")
            self.assertEqual(copied["png"], dest / "localflow.png")
            self.assertGreater((dest / "localflow.ico").stat().st_size, 1000)
            self.assertGreater((dest / "localflow.png").stat().st_size, 1000)

    def test_linux_desktop_install_autostart_and_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            data_dir = home / ".localflow"
            apps_dir = home / ".local" / "share" / "applications"
            apps_dir.mkdir(parents=True)
            legacy = apps_dir / "localflow-agent.desktop"
            legacy.write_text("[Desktop Entry]\nTerminal=true\n", encoding="utf-8")

            res = install_desktop_app(
                autostart=True,
                platform_name="linux",
                home=home,
                data_dir=data_dir,
                update_config=False,
            )
            self.assertEqual(res["platform"], "linux")
            self.assertFalse(legacy.exists())
            self.assertTrue(is_desktop_app_installed(platform_name="linux", home=home, data_dir=data_dir))
            self.assertTrue(is_autostart_enabled(platform_name="linux", home=home))

            main_desktop = apps_dir / "localflow.desktop"
            content = main_desktop.read_text(encoding="utf-8")
            self.assertIn("Terminal=false", content)
            self.assertIn("Icon=localflow", content)
            self.assertTrue((apps_dir / "localflow-color-picker.desktop").is_file())
            self.assertTrue((apps_dir / "localflow-recovery.desktop").is_file())
            self.assertTrue(
                (home / ".local" / "share" / "icons" / "hicolor" / "256x256" / "apps" / "localflow.png").is_file()
            )

            set_autostart(False, platform_name="linux", home=home, data_dir=data_dir)
            self.assertFalse(is_autostart_enabled(platform_name="linux", home=home))

            removed = uninstall_desktop_app(platform_name="linux", home=home, update_config=False)
            self.assertGreaterEqual(len(removed["removed"]), 4)
            self.assertFalse(is_desktop_app_installed(platform_name="linux", home=home, data_dir=data_dir))

    def test_macos_launch_agent_autostart_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            data_dir = home / ".localflow"
            set_autostart(True, platform_name="darwin", home=home, data_dir=data_dir)
            plist_path = autostart_entry_path(platform_name="darwin", home=home)
            self.assertTrue(plist_path.is_file())
            with open(plist_path, "rb") as fh:
                parsed = plistlib.load(fh)
            self.assertEqual(parsed["Label"], "com.localflow.agent")
            self.assertTrue(parsed["RunAtLoad"])

            set_autostart(False, platform_name="darwin", home=home, data_dir=data_dir)
            self.assertFalse(plist_path.is_file())

    def test_windows_start_menu_specs_and_legacy_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            appdata = Path(tmp) / "Roaming"
            data_dir = Path(tmp) / ".localflow"
            paths = windows_start_menu_paths(appdata=appdata)
            paths["folder"].mkdir(parents=True, exist_ok=True)
            paths["legacy_agent"].write_bytes(b"old")

            captured: list[dict] = []

            def fake_batch(specs: list[dict]) -> list[str]:
                captured.extend(specs)
                for s in specs:
                    p = Path(s["path"])
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"lnk")
                return [s["path"] for s in specs]

            with patch("localflow_agent.desktop_app._run_windows_shortcut_batch", side_effect=fake_batch):
                res = install_desktop_app(
                    platform_name="win32",
                    appdata=appdata,
                    data_dir=data_dir,
                    update_config=False,
                )

            self.assertFalse(paths["legacy_agent"].exists())
            self.assertTrue(is_desktop_app_installed(platform_name="win32", appdata=appdata, data_dir=data_dir))
            self.assertEqual(len(captured), 4)
            names = [Path(s["path"]).name for s in captured]
            self.assertEqual(
                names,
                [
                    "LocalFlow.lnk",
                    "LocalFlow Color Picker.lnk",
                    "LocalFlow Recovery.lnk",
                    "LocalFlow Pill Demo.lnk",
                ],
            )
            self.assertTrue(captured[0]["icon"].endswith("localflow.ico,0"))
            self.assertEqual(len(res["created"]), 4)

    def test_entrypoints_and_subprocess_binding(self) -> None:
        self.assertTrue(hasattr(localflow_agent, "subprocess"))
        self.assertTrue(callable(getattr(localflow_agent, "desktop_main", None)))
        self.assertTrue(callable(getattr(localflow_agent, "main", None)))

    def test_single_instance_guard_blocks_duplicate(self) -> None:
        mutex_name = f"Local\\LocalFlowTestMutex_{id(self)}"
        first = SingleInstanceGuard(name=mutex_name)
        second = SingleInstanceGuard(name=mutex_name)
        try:
            self.assertTrue(first.acquire())
            self.assertFalse(second.acquire())
        finally:
            first.release()
            second.release()

        third = SingleInstanceGuard(name=mutex_name)
        try:
            self.assertTrue(third.acquire())
        finally:
            third.release()

    def test_injected_aware_hotkeys_matches_pynput_182_and_logitech_ralt_period(self) -> None:
        try:
            from pynput.keyboard import Key, KeyCode
            from localflow_agent.hotkeys import InjectedAwareHotKeys
        except ImportError as exc:
            if sys.platform.startswith("linux") and "DISPLAY" not in __import__("os").environ:
                self.skipTest(f"Headless Linux without DISPLAY: {exc}")
            raise

        hits: list[str] = []
        hk = InjectedAwareHotKeys(
            {
                "<alt_l>+l": lambda: hits.append("alt+l"),
                "<alt_r>+l": lambda: hits.append("alt+l"),
                "<alt_gr>+l": lambda: hits.append("alt+l"),
                "<alt_l>+.": lambda: hits.append("alt+."),
                "<alt_r>+.": lambda: hits.append("alt+."),
                "<alt_gr>+.": lambda: hits.append("alt+."),
                "<ctrl_l>+.": lambda: hits.append("ctrl+."),
                "<ctrl_r>+.": lambda: hits.append("ctrl+."),
                "<alt_l>+r": lambda: hits.append("alt+r"),
                "<alt_l>+[": lambda: hits.append("alt+["),
                "<alt_l>+]": lambda: hits.append("alt+]"),
            }
        )

        # 1. Logitech Options+ side button sends Right Alt (Key.alt_r) + '.' injected
        hk._on_press(Key.alt_r, injected=True)
        hk._on_press(KeyCode.from_char("."), injected=True)
        hk._on_release(KeyCode.from_char("."), injected=True)
        hk._on_release(Key.alt_r, injected=True)

        # 2. VK-only injected period (char=None, vk=0xBE) with Right Alt
        hk._on_press(Key.alt_r, injected=True)
        hk._on_press(KeyCode.from_vk(0xBE), injected=True)
        hk._on_release(KeyCode.from_vk(0xBE), injected=True)
        hk._on_release(Key.alt_r, injected=True)

        # 3. Physical keyboard Left Alt + L
        hk._on_press(Key.alt_l, injected=False)
        hk._on_press(KeyCode.from_char("l"), injected=False)
        hk._on_release(KeyCode.from_char("l"), injected=False)
        hk._on_release(Key.alt_l, injected=False)

        # 4. Secondary toggle Ctrl + .
        hk._on_press(Key.ctrl_l, injected=True)
        hk._on_press(KeyCode.from_vk(0xBE), injected=True)
        hk._on_release(KeyCode.from_vk(0xBE), injected=True)
        hk._on_release(Key.ctrl_l, injected=True)

        # 5. TTS hotkeys (Alt+R, Alt+[, Alt+])
        for ch in ("r", "[", "]"):
            hk._on_press(Key.alt_l, injected=False)
            hk._on_press(KeyCode.from_char(ch), injected=False)
            hk._on_release(KeyCode.from_char(ch), injected=False)
            hk._on_release(Key.alt_l, injected=False)

        self.assertEqual(hits, ["alt+.", "alt+.", "alt+l", "ctrl+.", "alt+r", "alt+[", "alt+]"])

    def test_paste_ctrl_v_after_alt_period_cannot_retrigger_ctrl_period(self) -> None:
        try:
            from pynput.keyboard import Key, KeyCode
            from localflow_agent.hotkeys import InjectedAwareHotKeys
        except ImportError as exc:
            if sys.platform.startswith("linux") and "DISPLAY" not in __import__("os").environ:
                self.skipTest(f"Headless Linux without DISPLAY: {exc}")
            raise

        hits: list[str] = []
        pasting = {"active": False}
        hk = InjectedAwareHotKeys(
            {
                "<alt_l>+.": lambda: hits.append("alt+."),
                "<ctrl_l>+.": lambda: hits.append("ctrl+."),
            },
            should_ignore=lambda: pasting["active"],
        )

        # User taps Alt+. to stop recording; simulate missed '.' release before paste
        hk._on_press(Key.alt_r, injected=True)
        hk._on_press(KeyCode.from_char("."), injected=True)

        # Even if Ctrl+V arrives right after (both during and right after pasting_in_progress),
        # <ctrl>+. must NEVER trigger from stale '.' state.
        pasting["active"] = True
        hk._on_press(Key.ctrl_l, injected=True)
        hk._on_press(KeyCode.from_char("v"), injected=True)
        hk._on_release(KeyCode.from_char("v"), injected=True)
        hk._on_release(Key.ctrl_l, injected=True)
        pasting["active"] = False

        # Stray Ctrl press after paste finishes also must not combine with stale '.'
        hk._on_press(Key.ctrl_l, injected=True)
        hk._on_release(Key.ctrl_l, injected=True)

        self.assertEqual(hits, ["alt+."])

    def test_synthesize_ready_chime_is_clean_stereo_float32(self) -> None:
        import numpy as np
        from localflow_agent.ready_chime import SAMPLE_RATE, synthesize_ready_chime

        audio = synthesize_ready_chime(volume=0.20)
        self.assertEqual(audio.dtype, np.float32)
        self.assertEqual(audio.ndim, 2)
        self.assertEqual(audio.shape[1], 2)
        self.assertGreater(audio.shape[0], int(SAMPLE_RATE * 0.5))
        self.assertTrue(np.all(np.isfinite(audio)))
        self.assertAlmostEqual(float(np.max(np.abs(audio))), 0.20, places=2)
        # Raised-cosine attack guarantees zero click at sample 0
        self.assertAlmostEqual(float(audio[0, 0]), 0.0, places=5)

    def test_ready_chime_wav_bytes_and_fast_import_budget(self) -> None:
        import io
        import subprocess
        import wave
        from localflow_agent.ready_chime import SAMPLE_RATE, synthesize_ready_chime_wav_bytes

        wav_bytes = synthesize_ready_chime_wav_bytes(volume=0.20)
        self.assertTrue(wav_bytes.startswith(b"RIFF"))
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 2)
            self.assertEqual(wf.getsampwidth(), 2)
            self.assertEqual(wf.getframerate(), SAMPLE_RATE)
            self.assertGreater(wf.getnframes(), int(SAMPLE_RATE * 0.5))

        # Fresh subprocess import check: importing localflow_agent must stay light
        # so the boot vortex launches immediately without waiting on heavy libs.
        agent_root = str(Path(__file__).resolve().parents[1])
        code = (
            f"import sys; sys.path.insert(0, {agent_root!r}); "
            "import localflow_agent; "
            "heavy = [m for m in ('scipy','numpy','sounddevice','requests','pyautogui','dotenv') if m in sys.modules]; "
            "print('HEAVY:' + ','.join(heavy))"
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        heavy_line = next(
            (ln.split("HEAVY:", 1)[1] for ln in proc.stdout.splitlines() if ln.startswith("HEAVY:")),
            "",
        )
        loaded_heavy = [m for m in heavy_line.split(",") if m]
        self.assertEqual(loaded_heavy, [], f"Heavy modules imported eagerly at startup: {loaded_heavy}")

    def test_fast_env_loader_strips_inline_comments_and_quotes(self) -> None:
        import os
        from localflow_agent.config import _load_env_file_fast

        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "\n".join(
                    [
                        "# full-line comment",
                        "LF_TEST_UNQUOTED=gsk_abc123   # inline comment",
                        "LF_TEST_QUOTED=\"keep # inside\" # trailing comment",
                        "export LF_TEST_SINGLE='val#1'",
                        "LF_TEST_MODE=cloud # cloud or local",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            keys = ("LF_TEST_UNQUOTED", "LF_TEST_QUOTED", "LF_TEST_SINGLE", "LF_TEST_MODE")
            for k in keys:
                os.environ.pop(k, None)
            try:
                _load_env_file_fast(env_file)
                self.assertEqual(os.environ["LF_TEST_UNQUOTED"], "gsk_abc123")
                self.assertEqual(os.environ["LF_TEST_QUOTED"], "keep # inside")
                self.assertEqual(os.environ["LF_TEST_SINGLE"], "val#1")
                self.assertEqual(os.environ["LF_TEST_MODE"], "cloud")
            finally:
                for k in keys:
                    os.environ.pop(k, None)

    def test_recovery_console_has_copy_path_and_explorer_buttons_with_root_guard(self) -> None:
        from localflow_agent.recovery_console import generate_recovery_console, reveal_in_file_manager

        with tempfile.TemporaryDirectory() as tmp:
            failed_dir = Path(tmp) / "failed"
            history_dir = Path(tmp) / "history"
            outside = Path(tmp) / "secret.txt"
            failed_dir.mkdir()
            history_dir.mkdir()
            outside.write_text("nope", encoding="utf-8")

            wav = failed_dir / "sample.wav"
            wav.write_bytes(b"RIFF")
            html_path = generate_recovery_console(
                [
                    {
                        "path": wav,
                        "status": "pending",
                        "recovered": False,
                        "mode": "raw",
                        "age_hours": 0.5,
                        "translate": False,
                        "error": "500",
                    }
                ],
                [],
                failed_dir=failed_dir,
                history_dir=history_dir,
                failed_retention_hours=72.0,
                history_retention_hours=72.0,
            )
            html_text = html_path.read_text(encoding="utf-8")
            self.assertIn("Copy audio path", html_text)
            self.assertIn("Open in Explorer", html_text)
            self.assertIn("Open Failed Folder", html_text)
            self.assertIn("/api/reveal", html_text)
            # Path traversal outside allowed_roots must be rejected
            self.assertFalse(reveal_in_file_manager(outside, [failed_dir, history_dir]))


if __name__ == "__main__":
    unittest.main()
