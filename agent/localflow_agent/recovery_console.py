"""
Recovery Console renderer and ephemeral local server for the LocalFlow Desktop Agent.

Purpose & Reasoning:
    Renders the self-contained ``recovery.html`` dashboard that ``--recover``
    opens. It shows BOTH failure surfaces in one place so the user can recover
    from any kind of dictation loss:

      * **Failed** tab — recordings where the transcription API failed. Audio
        is retained, so a retry re-runs the API (``--retry-failed-recording``).
        Includes one-click **Copy audio path** and **Open in Explorer** actions.
      * **Successful** tab — dictations where the API succeeded but the result
        was lost for a non-API reason. Only the *text* is kept, so recovery is
        a clipboard copy with NO API call.

    When opened interactively via ``localflow-recover`` / ``--recover`` / the
    System Tray, a tiny ephemeral ``127.0.0.1`` HTTP server backs the **Open in
    Explorer** button (highlighting the exact file in Windows Explorer / macOS
    Finder / Linux file manager) and auto-closes ~2.5s after the browser tab
    closes (0 MB RAM when idle). Static ``recovery.html`` is still written to
    disk so ``--no-open`` and offline viewing continue to work seamlessly.
"""

from __future__ import annotations

import html as html_module
import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional


def _format_age(hours: float) -> str:
    """Human-readable age string used by the recovery HTML dashboard."""
    if hours < 1:
        return f"{int(hours * 60)}m ago"
    if hours < 24:
        return f"{hours:.1f}h ago"
    return f"{hours / 24:.1f}d ago"


def _format_age_short(hours: float) -> str:
    """Compact age string for the CLI listings."""
    if hours < 1:
        return f"{int(hours * 60)}m"
    if hours < 24:
        return f"{hours:.1f}h"
    return f"{hours / 24:.1f}d"


def _file_url(path: Path) -> str:
    """Build a clickable file:// URL from a path (cross-platform separators)."""
    return html_module.escape(str(path).replace(os.sep, "/"))


def _json_for_script(value) -> str:
    """Serialize ``value`` as JSON that is safe to embed inside a ``<script>``."""
    return (
        json.dumps(value, ensure_ascii=False)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _is_within_roots(target: Path, allowed_roots: list[Path]) -> bool:
    """Return True iff `target` resolves inside one of `allowed_roots`."""
    try:
        resolved = target.resolve()
    except OSError:
        return False
    for root in allowed_roots:
        try:
            root_resolved = root.resolve()
            if resolved == root_resolved or resolved.is_relative_to(root_resolved):
                return True
        except OSError:
            continue
    return False


def reveal_in_file_manager(target_path: Path, allowed_roots: list[Path]) -> bool:
    """Open OS File Explorer / Finder / file manager highlighting `target_path`."""
    if not _is_within_roots(target_path, allowed_roots):
        return False
    resolved = target_path.resolve()
    if not resolved.exists():
        # If the user clicked "Open Failed/History Folder" on a fresh install,
        # create the root folder itself so Explorer opens cleanly.
        is_allowed_root = any(
            resolved == r.resolve()
            for r in allowed_roots
        )
        if is_allowed_root:
            resolved.mkdir(parents=True, exist_ok=True)
        elif resolved.parent.exists() and _is_within_roots(resolved.parent, allowed_roots):
            # Fall back to parent folder if the file was already cleaned up.
            resolved = resolved.parent
        else:
            return False

    try:
        if sys.platform == "win32":
            win_path = os.path.normpath(str(resolved))
            if resolved.is_file():
                subprocess.Popen(["explorer", "/select,", win_path])
            else:
                subprocess.Popen(["explorer", win_path])
        elif sys.platform == "darwin":
            if resolved.is_file():
                subprocess.Popen(["open", "-R", str(resolved)])
            else:
                subprocess.Popen(["open", str(resolved)])
        else:
            folder = resolved if resolved.is_dir() else resolved.parent
            subprocess.Popen(["xdg-open", str(folder)])
        return True
    except Exception:
        return False


def _failed_row_html(e: dict, idx: int) -> str:
    """Render one Failed-tab row (audio retained, retry re-runs the API)."""
    wav = e["path"]
    sidecar_path = wav.with_suffix(".json")
    transcript_path = wav.with_suffix(".txt")
    status = e["status"]
    mode = e["mode"] or "unknown"
    badge_class = "badge badge-recovered" if e["recovered"] else "badge badge-pending"
    retry_cmd = f'localflow-agent --retry-failed-recording "{wav}"'
    transcript_link = ""
    if transcript_path.exists():
        transcript_link = (
            f'<a class="link file-link" data-raw-path="{html_module.escape(str(transcript_path))}" '
            f'href="file:///{_file_url(transcript_path)}">transcript</a>'
        )
    error_html = ""
    if e["error"]:
        error_html = f'<div class="error">Error: {html_module.escape(str(e["error"]))}</div>'
    agent_note = ""
    if mode == "agent" and not e["recovered"]:
        agent_note = (
            '<div class="note">Agent mode retries transcribe only by default. '
            "Add --retry-agent-query to replay the web-search answer.</div>"
        )
    return f"""
            <div class="row {"recovered-row" if e["recovered"] else ""}">
              <div class="row-head">
                <span class="{badge_class}">{html_module.escape(status)}</span>
                <span class="mode">{html_module.escape(mode)}</span>
                <span class="age">{html_module.escape(_format_age(e["age_hours"]))}</span>
                {("<span class='translated'>translated</span>") if e["translate"] else ""}
              </div>
              <div class="filename">{html_module.escape(str(wav))}</div>
              {error_html}
              {agent_note}
              <div class="links">
                <button class="actionbtn copy-path-btn" data-failed-idx="{idx}" title="Copy the exact audio file path">Copy audio path</button>
                <button class="actionbtn reveal-btn" data-failed-idx="{idx}" title="Reveal and select this audio file in File Explorer">Open in Explorer</button>
                <a class="link file-link" data-raw-path="{html_module.escape(str(wav))}" href="file:///{_file_url(wav)}">audio</a>
                <a class="link file-link" data-raw-path="{html_module.escape(str(sidecar_path))}" href="file:///{_file_url(sidecar_path)}">metadata</a>
                {transcript_link}
              </div>
              {"<!-- recovered -->" if e["recovered"] else f'<div class="cmd" title="Click to copy retry command"><code>{html_module.escape(retry_cmd)}</code></div>'}
            </div>"""


def _preview(text: str, limit: int = 300) -> str:
    """Return a single-line preview of a transcript for the dashboard."""
    flat = " ".join(text.split())
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1].rstrip() + "\u2026"


def _successful_row_html(e: dict, idx: int) -> str:
    """Render one Successful-tab row (text saved, copy needs no API call)."""
    txt = e["txt_path"]
    json_path = e["json_path"]
    mode = e["mode"] or "unknown"
    chars = e.get("chars", len(e.get("text", "")))
    preview = _preview(e.get("text", ""))
    preview_html = html_module.escape(preview) if preview else '<span class="muted">empty transcript</span>'
    return f"""
            <div class="row history-row">
              <div class="row-head">
                <span class="badge badge-success">SUCCESS</span>
                <span class="mode">{html_module.escape(mode)}</span>
                <span class="age">{html_module.escape(_format_age(e["age_hours"]))}</span>
                <span class="chars">{chars} chars</span>
                {("<span class='translated'>translated</span>") if e["translate"] else ""}
              </div>
              <div class="preview">{preview_html}</div>
              <div class="links">
                <button class="copybtn" data-idx="{idx}" title="Copy this text to the clipboard">Copy text</button>
                <button class="actionbtn copy-hist-path-btn" data-hist-idx="{idx}" title="Copy the text file path">Copy path</button>
                <button class="actionbtn reveal-hist-btn" data-hist-idx="{idx}" title="Reveal this file in File Explorer">Open in Explorer</button>
                <a class="link file-link" data-raw-path="{html_module.escape(str(txt))}" href="file:///{_file_url(txt)}">text file</a>
                <a class="link file-link" data-raw-path="{html_module.escape(str(json_path))}" href="file:///{_file_url(json_path)}">metadata</a>
              </div>
            </div>"""


def generate_recovery_console(
    failed_entries: list,
    history_entries: list,
    *,
    failed_dir: Path,
    history_dir: Path,
    failed_retention_hours: float,
    history_retention_hours: float,
) -> Path:
    """Write a self-contained tabbed ``recovery.html`` dashboard."""
    recoverable = [e for e in failed_entries if not e["recovered"]]
    recovered = [e for e in failed_entries if e["recovered"]]

    failed_rows = (
        "\n".join(_failed_row_html(e, i) for i, e in enumerate(failed_entries))
        if failed_entries
        else '<p class="empty">No failed recordings. Audio is only kept when transcription fails.</p>'
    )
    history_rows = (
        "\n".join(_successful_row_html(e, i) for i, e in enumerate(history_entries))
        if history_entries
        else '<p class="empty">No successful transcripts in the retention window.</p>'
    )

    default_tab = "history" if (not failed_entries and history_entries) else "failed"
    failed_active = "active" if default_tab == "failed" else ""
    history_active = "active" if default_tab == "history" else ""

    history_texts_js = _json_for_script([e.get("text", "") for e in history_entries])
    failed_paths_js = _json_for_script([str(e["path"]) for e in failed_entries])
    history_paths_js = _json_for_script([str(e["txt_path"]) for e in history_entries])
    dirs_js = _json_for_script({"failed": str(failed_dir), "history": str(history_dir)})

    failed_dir.mkdir(parents=True, exist_ok=True)
    html_path = failed_dir / "recovery.html"
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")

    document = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LocalFlow Recovery Console</title>
<style>
  :root {{
    --bg: #0f1117; --panel: #1a1d27; --panel-2: #222634; --text: #e6e8ef;
    --muted: #9aa0b4; --accent: #5b9dff; --green: #3fb950; --amber: #d29922;
    --red: #f85149; --border: #2c3142;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; background: var(--bg); color: var(--text);
    font: 14px/1.5 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    padding: 24px clamp(16px, 5vw, 48px);
  }}
  header h1 {{ margin: 0 0 4px; font-size: 22px; }}
  header .sub {{ color: var(--muted); margin-bottom: 16px; }}
  .stats {{ display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 8px; }}
  .stat {{ background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 10px 14px; min-width: 120px; }}
  .stat .n {{ font-size: 22px; font-weight: 600; }}
  .stat .l {{ color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .04em; }}
  .privacy {{ background: var(--panel-2); border: 1px solid var(--border); border-left: 3px solid var(--accent); border-radius: 6px; padding: 10px 14px; color: var(--muted); margin: 16px 0 16px; font-size: 13px; }}
  .bar {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 16px; }}
  .tabs {{ display: flex; gap: 8px; }}
  .tab {{ background: var(--panel); border: 1px solid var(--border); color: var(--muted); border-radius: 8px; padding: 8px 16px; cursor: pointer; font-size: 14px; font-weight: 600; }}
  .tab.active {{ background: var(--panel-2); color: var(--text); border-color: var(--accent); }}
  .tab .count {{ font-size: 12px; opacity: .8; margin-left: 4px; }}
  .folder-actions {{ display: flex; gap: 8px; flex-wrap: wrap; }}
  .section {{ display: none; }}
  .section.active {{ display: block; }}
  .row {{ background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; margin-bottom: 12px; }}
  .recovered-row {{ opacity: .65; }}
  .row-head {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }}
  .badge {{ font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: .05em; padding: 2px 8px; border-radius: 999px; }}
  .badge-pending {{ background: rgba(210,153,34,.15); color: var(--amber); }}
  .badge-recovered {{ background: rgba(63,185,80,.15); color: var(--green); }}
  .badge-success {{ background: rgba(91,157,255,.15); color: var(--accent); }}
  .mode {{ background: var(--panel-2); border: 1px solid var(--border); border-radius: 4px; padding: 1px 8px; font-size: 12px; color: var(--text); }}
  .age, .translated, .chars {{ color: var(--muted); font-size: 12px; }}
  .filename {{ font-family: ui-monospace, "SF Mono", Consolas, monospace; font-size: 12px; color: var(--muted); word-break: break-all; margin-bottom: 6px; }}
  .preview {{ color: var(--text); font-size: 13px; margin-bottom: 6px; opacity: .9; }}
  .muted {{ color: var(--muted); font-style: italic; }}
  .error {{ color: var(--red); font-size: 13px; margin: 4px 0; }}
  .note {{ color: var(--muted); font-size: 12px; margin: 4px 0; }}
  .links {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-top: 8px; }}
  .link {{ color: var(--accent); text-decoration: none; font-size: 13px; }}
  .link:hover {{ text-decoration: underline; }}
  .copybtn, .actionbtn {{
    background: var(--panel-2); border: 1px solid var(--border); color: var(--text);
    border-radius: 6px; padding: 5px 11px; cursor: pointer; font-size: 12.5px; font-weight: 600;
    transition: border-color 0.15s ease;
  }}
  .copybtn:hover, .actionbtn:hover {{ border-color: var(--accent); }}
  .cmd {{ margin-top: 10px; background: var(--bg); border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px; cursor: pointer; }}
  .cmd code {{ font-family: ui-monospace, "SF Mono", Consolas, monospace; font-size: 12px; color: var(--text); word-break: break-all; }}
  .empty {{ color: var(--muted); }}
  footer {{ color: var(--muted); font-size: 12px; margin-top: 24px; }}
</style>
</head>
<body>
  <header>
    <h1>LocalFlow Recovery Console</h1>
    <div class="sub">Recover dictations from the last {failed_retention_hours:g}h (failed) / {history_retention_hours:g}h (successful). <b>Successful</b> entries need no API call &mdash; just copy the saved text.</div>
  </header>

  <div class="stats">
    <div class="stat"><div class="n">{len(recoverable)}</div><div class="l">Failed (retry)</div></div>
    <div class="stat"><div class="n">{len(recovered)}</div><div class="l">Recovered</div></div>
    <div class="stat"><div class="n">{len(history_entries)}</div><div class="l">Successful</div></div>
    <div class="stat"><div class="n">{failed_retention_hours:g}h</div><div class="l">Failed retention</div></div>
    <div class="stat"><div class="n">{history_retention_hours:g}h</div><div class="l">History retention</div></div>
  </div>

  <div class="privacy">
    Local-first. <b>Failed</b> tab: audio is kept so you can copy the file path, reveal it in File Explorer, or retry your transcription endpoint. <b>Successful</b> tab: only the returned text is kept (no audio), so copy-to-clipboard never touches the API.
  </div>

  <div class="bar">
    <div class="tabs">
      <div class="tab {failed_active}" data-tab="failed">Failed<span class="count">{len(failed_entries)}</span></div>
      <div class="tab {history_active}" data-tab="history">Successful<span class="count">{len(history_entries)}</span></div>
    </div>
    <div class="folder-actions">
      <button class="actionbtn" id="openFailedFolderBtn" title="Open the failed-recordings folder in File Explorer">Open Failed Folder</button>
      <button class="actionbtn" id="openHistoryFolderBtn" title="Open the transcript history folder in File Explorer">Open History Folder</button>
    </div>
  </div>

  <div class="section {failed_active}" id="section-failed">
    {failed_rows}
  </div>

  <div class="section {history_active}" id="section-history">
    {history_rows}
  </div>

  <footer>Generated {html_module.escape(now_str)} &middot; failed: {html_module.escape(str(failed_dir))} &middot; history: {html_module.escape(str(history_dir))}</footer>

  <script>
    var HISTORY_TEXTS = {history_texts_js};
    var FAILED_PATHS = {failed_paths_js};
    var HISTORY_PATHS = {history_paths_js};
    var DIRS = {dirs_js};
    var IS_HTTP = window.location.protocol === 'http:' || window.location.protocol === 'https:';

    function flashButton(btn, label) {{
      var original = btn.getAttribute('data-orig') || btn.innerText;
      btn.setAttribute('data-orig', original);
      btn.innerText = label;
      btn.style.borderColor = '#3fb950';
      setTimeout(function(){{ btn.innerText = original; btn.style.borderColor = ''; }}, 1100);
    }}

    function copyText(text, btn, okLabel) {{
      navigator.clipboard.writeText(text).then(function(){{
        flashButton(btn, okLabel || 'Copied!');
      }});
    }}

    function revealPath(path, btn) {{
      if (IS_HTTP) {{
        fetch('/api/reveal', {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify({{ path: path }})
        }}).then(function(r){{ return r.json(); }}).then(function(res){{
          if (res && res.ok) {{
            flashButton(btn, 'Opened!');
          }} else {{
            copyText(path, btn, 'Path copied!');
          }}
        }}).catch(function(){{
          copyText(path, btn, 'Path copied!');
        }});
      }} else {{
        // Static file:// fallback: copy path so user can paste directly into Explorer address bar.
        copyText(path, btn, 'Path copied!');
      }}
    }}

    // When served via the local recovery server, rewrite file:// links to /api/file so they open cleanly.
    if (IS_HTTP) {{
      document.querySelectorAll('.file-link').forEach(function(a){{
        var raw = a.getAttribute('data-raw-path');
        if (raw) {{
          a.setAttribute('href', '/api/file?path=' + encodeURIComponent(raw));
          a.setAttribute('target', '_blank');
        }}
      }});
      window.addEventListener('pagehide', function(){{
        if (navigator.sendBeacon) {{
          navigator.sendBeacon('/api/bye', '{{}}');
        }}
      }});
    }}

    // Tab switching.
    document.querySelectorAll('.tab').forEach(function(t){{
      t.addEventListener('click', function(){{
        document.querySelectorAll('.tab').forEach(function(x){{ x.classList.remove('active'); }});
        document.querySelectorAll('.section').forEach(function(x){{ x.classList.remove('active'); }});
        t.classList.add('active');
        document.getElementById('section-' + t.getAttribute('data-tab')).classList.add('active');
      }});
    }});

    // Top-level folder buttons.
    document.getElementById('openFailedFolderBtn').addEventListener('click', function(){{
      revealPath(DIRS.failed, this);
    }});
    document.getElementById('openHistoryFolderBtn').addEventListener('click', function(){{
      revealPath(DIRS.history, this);
    }});

    // Failed-tab Copy audio path & Open in Explorer buttons.
    document.querySelectorAll('.copy-path-btn').forEach(function(btn){{
      btn.addEventListener('click', function(){{
        var p = FAILED_PATHS[parseInt(btn.getAttribute('data-failed-idx'), 10)] || '';
        copyText(p, btn, 'Path copied!');
      }});
    }});
    document.querySelectorAll('.reveal-btn').forEach(function(btn){{
      btn.addEventListener('click', function(){{
        var p = FAILED_PATHS[parseInt(btn.getAttribute('data-failed-idx'), 10)] || '';
        revealPath(p, btn);
      }});
    }});

    // Failed-tab retry commands: click to copy.
    document.querySelectorAll('.cmd').forEach(function(el){{
      el.addEventListener('click', function(){{
        navigator.clipboard.writeText(el.innerText.trim()).then(function(){{
          el.style.borderColor = '#3fb950';
          setTimeout(function(){{ el.style.borderColor = ''; }}, 800);
        }});
      }});
    }});

    // Successful-tab Copy text, Copy path, and Open in Explorer buttons.
    document.querySelectorAll('.copybtn').forEach(function(btn){{
      btn.addEventListener('click', function(){{
        var text = HISTORY_TEXTS[parseInt(btn.getAttribute('data-idx'), 10)] || '';
        copyText(text, btn, 'Copied!');
      }});
    }});
    document.querySelectorAll('.copy-hist-path-btn').forEach(function(btn){{
      btn.addEventListener('click', function(){{
        var p = HISTORY_PATHS[parseInt(btn.getAttribute('data-hist-idx'), 10)] || '';
        copyText(p, btn, 'Path copied!');
      }});
    }});
    document.querySelectorAll('.reveal-hist-btn').forEach(function(btn){{
      btn.addEventListener('click', function(){{
        var p = HISTORY_PATHS[parseInt(btn.getAttribute('data-hist-idx'), 10)] || '';
        revealPath(p, btn);
      }});
    }});
  </script>
</body>
</html>
"""
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(document)
    return html_path


def serve_recovery_console(
    html_path: Path,
    *,
    failed_dir: Path,
    history_dir: Path,
    open_browser: bool = True,
    auto_close_on_tab_exit: bool = True,
) -> None:
    """Serve `recovery.html` over an ephemeral 127.0.0.1 server so Open in Explorer works natively."""
    html_bytes = html_path.read_bytes()
    allowed_roots = [failed_dir, history_dir]
    shutdown_lock = threading.Lock()
    shutdown_timer: list[Optional[threading.Timer]] = [None]
    server_ref: list[Optional[ThreadingHTTPServer]] = [None]

    def _cancel_shutdown() -> None:
        with shutdown_lock:
            if shutdown_timer[0] is not None:
                shutdown_timer[0].cancel()
                shutdown_timer[0] = None

    def _schedule_shutdown(delay: float = 2.5) -> None:
        if not auto_close_on_tab_exit:
            return
        with shutdown_lock:
            if shutdown_timer[0] is not None:
                shutdown_timer[0].cancel()

            def _stop() -> None:
                srv = server_ref[0]
                if srv is not None:
                    srv.shutdown()

            t = threading.Timer(delay, _stop)
            t.daemon = True
            t.start()
            shutdown_timer[0] = t

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            return

        def _send_json(self, data: dict, status: int = 200) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            _cancel_shutdown()
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path in ("/", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
                return

            if parsed.path == "/api/file":
                params = urllib.parse.parse_qs(parsed.query)
                raw = (params.get("path") or [""])[0]
                target = Path(raw)
                if not raw or not _is_within_roots(target, allowed_roots) or not target.is_file():
                    self.send_error(404)
                    return
                ext = target.suffix.lower()
                ctype = {
                    ".wav": "audio/wav",
                    ".json": "application/json; charset=utf-8",
                    ".txt": "text/plain; charset=utf-8",
                }.get(ext, "application/octet-stream")
                data = target.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            self.send_error(404)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except Exception:
                body = {}

            if self.path == "/api/bye":
                self._send_json({"ok": True})
                _schedule_shutdown(2.5)
                return

            _cancel_shutdown()
            if self.path == "/api/reveal":
                target_str = str(body.get("path") or "")
                ok = bool(target_str) and reveal_in_file_manager(Path(target_str), allowed_roots)
                self._send_json({"ok": ok}, status=200 if ok else 403)
                return

            self.send_error(404)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server_ref[0] = server
    url = f"http://127.0.0.1:{server.server_address[1]}/"

    if open_browser:
        threading.Timer(0.2, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        _cancel_shutdown()
        server.server_close()
