"""Unit tests for the LocalFlow GPU pill client, Highlight-to-TTS pipeline, and color customizer."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from localflow_agent.pill_client import PillOverlay
from localflow_agent.pill_customizer import DEFAULT_STATE_CHORDS, load_theme, save_theme
from localflow_agent.tts_player import TtsPlayer, _looks_plain, _plain_clean, _strip_think


class TestPillAndTts(unittest.TestCase):
    def test_plain_clean_strips_code_and_markdown(self) -> None:
        raw = "## Heading\n\nFixed `auth.ts:12`.\n```ts\nconst x = 1;\n```\nSee [docs](https://example.com)."
        cleaned = _plain_clean(raw)
        self.assertNotIn("```", cleaned)
        self.assertNotIn("##", cleaned)
        self.assertIn("Fixed auth.ts:12", cleaned)
        self.assertIn("docs", cleaned)

    def test_strip_think_removes_reasoning_blocks(self) -> None:
        self.assertEqual(_strip_think("<think>internal</think>Final spoken sentence."), "Final spoken sentence.")
        self.assertTrue(_looks_plain("This is a short plain sentence."))
        self.assertFalse(_looks_plain("Check `src/main.rs` for details."))

    def test_pill_overlay_maps_legacy_statuses_cleanly(self) -> None:
        sent: list[dict] = []
        fallback = MagicMock()
        pill = PillOverlay(fallback_overlay=fallback)
        pill._send = lambda payload: (sent.append(payload) or True)  # type: ignore[method-assign]

        pill.show(translating=False)
        pill.show(translating=True)
        pill.show_status("Formatting MARKDOWN...", duration=0)
        pill.show_status("Saved for recovery", duration=1.5)
        pill.show_status("Formatted", duration=1.0)
        pill.hide()

        states = [p["state"] for p in sent]
        self.assertEqual(states, ["dictating", "translating", "refining", "error", "done", "hidden"])
        fallback.show.assert_not_called()

    def test_tts_player_dispatches_pill_hover_actions(self) -> None:
        overlay = MagicMock()
        player = TtsPlayer(overlay)
        player.toggle_pause = MagicMock(return_value=True)
        player.seek_relative = MagicMock(return_value=True)
        player.seek_percent = MagicMock(return_value=True)
        player.stop = MagicMock()
        player.replay_last = MagicMock(return_value=True)

        player.handle_pill_action({"action": "toggle_pause"})
        player.handle_pill_action({"action": "seek_rel", "seconds": -1.0})
        player.handle_pill_action({"action": "seek_pct", "value": 0.42})
        player.handle_pill_action({"action": "skip"})
        player.handle_pill_action({"action": "play_unheard"})

        player.toggle_pause.assert_called_once()
        player.seek_relative.assert_called_once_with(-1.0)
        player.seek_percent.assert_called_once_with(0.42)
        player.stop.assert_called_once()
        player.replay_last.assert_called_once()

    def test_theme_roundtrip_preserves_four_ribbons_per_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            theme_path = Path(tmp) / "pill-theme.json"
            with patch("localflow_agent.pill_customizer.THEME_FILE", theme_path), patch(
                "localflow_agent.pill_customizer.notify_running_pill", return_value=False
            ):
                theme = load_theme()
                self.assertEqual(theme["ribbon_count"], 4)
                self.assertEqual(theme["states"]["speaking"], DEFAULT_STATE_CHORDS["speaking"])
                theme["states"]["speaking"] = ["#FFFFFF", "#112233", "#445566", "#778899"]
                save_theme(theme)
                reloaded = load_theme()
                self.assertEqual(reloaded["states"]["speaking"], ["#FFFFFF", "#112233", "#445566", "#778899"])


if __name__ == "__main__":
    unittest.main()
