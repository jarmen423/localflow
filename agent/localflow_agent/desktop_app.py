"""Cross-platform desktop app integration for LocalFlow.

Registers LocalFlow as a first-class desktop application without any external
dependencies:
  - Windows: Start Menu shortcuts (`LocalFlow.lnk` + tools folder) pointing at
    the windowless GUI launcher (`localflow.exe`) with the custom multi-res
    `localflow.ico`, plus optional Startup folder autostart.
  - Linux: XDG `.desktop` entries (`Terminal=false`) and hicolor 256px app icon,
    plus optional `~/.config/autostart/localflow.desktop`.
  - macOS: App icon copy + optional `~/Library/LaunchAgents/com.localflow.agent.plist`.

Also provides `ensure_desktop_app_installed()` so users who install via
`pip install` or `uv tool install` automatically get Start Menu / desktop
entries on first launch (unless they explicitly opted out via `--uninstall-app`
or `LOCALFLOW_NO_DESKTOP_INSTALL=1`).
"""

from __future__ import annotations

import json
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from .config import CONFIG_DIR, _load_config_file, _save_config_file, log_debug, log_info, log_warning

APP_NAME = "LocalFlow"
APP_USER_MODEL_ID = "LocalFlow.DesktopApp"
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
MACOS_LAUNCH_AGENT_LABEL = "com.localflow.agent"


def _effective_platform(platform_name: Optional[str] = None) -> str:
    return (platform_name or sys.platform).lower()


def _windows_appdata(appdata: Optional[Path] = None) -> Path:
    if appdata is not None:
        return Path(appdata)
    raw = os.environ.get("APPDATA")
    if raw:
        return Path(raw)
    return Path.home() / "AppData" / "Roaming"


def ensure_icon_files(target_dir: Optional[Path] = None) -> dict[str, Optional[Path]]:
    """Copy packaged LocalFlow icon assets into `~/.localflow/` (idempotent)."""
    dest_dir = Path(target_dir) if target_dir is not None else CONFIG_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Optional[Path]] = {"ico": None, "png": None}

    for key, filename in (("ico", "localflow.ico"), ("png", "localflow.png")):
        src = ASSETS_DIR / filename
        dst = dest_dir / filename
        if src.is_file():
            try:
                needs_copy = (
                    not dst.is_file()
                    or dst.stat().st_size != src.stat().st_size
                    or src.stat().st_mtime > dst.stat().st_mtime + 1.0
                )
                if needs_copy:
                    shutil.copy2(src, dst)
            except OSError as exc:
                log_debug(f"Could not copy icon {filename}: {exc}")
        if dst.is_file():
            result[key] = dst
        elif src.is_file():
            result[key] = src
    return result


def find_gui_launcher(platform_name: Optional[str] = None) -> tuple[str, list[str]]:
    """Return `(executable, prefix_args)` for launching LocalFlow windowlessly."""
    plat = _effective_platform(platform_name)
    exe_dir = Path(sys.executable).resolve().parent
    local_bin = Path.home() / ".local" / "bin"

    if plat == "win32":
        candidates = [
            local_bin / "localflow.exe",
            exe_dir / "localflow.exe",
        ]
        which_hit = shutil.which("localflow.exe") or shutil.which("localflow")
        if which_hit and which_hit.lower().endswith(".exe"):
            candidates.append(Path(which_hit))
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate), []

        pythonw = exe_dir / "pythonw.exe"
        if pythonw.is_file():
            return str(pythonw), ["-m", "localflow_agent", "--desktop"]

        agent_exe = shutil.which("localflow-agent.exe") or str(local_bin / "localflow-agent.exe")
        if Path(agent_exe).is_file():
            return str(agent_exe), []
        return sys.executable, ["-m", "localflow_agent", "--desktop"]

    # macOS / Linux
    for name in ("localflow", "localflow-agent"):
        for candidate in (exe_dir / name, local_bin / name):
            if candidate.is_file():
                return str(candidate), []
        which_hit = shutil.which(name)
        if which_hit:
            return which_hit, []
    return sys.executable, ["-m", "localflow_agent", "--desktop"]


def find_cli_launcher(platform_name: Optional[str] = None) -> str:
    """Return path to the CLI `localflow-agent` command if installed."""
    plat = _effective_platform(platform_name)
    exe_name = "localflow-agent.exe" if plat == "win32" else "localflow-agent"
    for candidate in (
        Path(sys.executable).resolve().parent / exe_name,
        Path.home() / ".local" / "bin" / exe_name,
    ):
        if candidate.is_file():
            return str(candidate)
    return shutil.which(exe_name) or shutil.which("localflow-agent") or sys.executable


def windows_start_menu_paths(appdata: Optional[Path] = None) -> dict[str, Path]:
    """Return standard Windows Start Menu paths for LocalFlow."""
    programs = _windows_appdata(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    folder = programs / APP_NAME
    return {
        "programs": programs,
        "folder": folder,
        "main": programs / f"{APP_NAME}.lnk",
        "color_picker": folder / "LocalFlow Color Picker.lnk",
        "recovery": folder / "LocalFlow Recovery.lnk",
        "pill_demo": folder / "LocalFlow Pill Demo.lnk",
        "legacy_agent": folder / "LocalFlow Agent.lnk",
        "legacy_folder_main": folder / f"{APP_NAME}.lnk",
    }


def autostart_entry_path(
    platform_name: Optional[str] = None,
    home: Optional[Path] = None,
    appdata: Optional[Path] = None,
) -> Path:
    """Return the OS-native autostart file path for LocalFlow."""
    plat = _effective_platform(platform_name)
    home_dir = Path(home) if home is not None else Path.home()
    if plat == "win32":
        return _windows_appdata(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / f"{APP_NAME}.lnk"
    if plat == "darwin":
        return home_dir / "Library" / "LaunchAgents" / f"{MACOS_LAUNCH_AGENT_LABEL}.plist"
    return home_dir / ".config" / "autostart" / "localflow.desktop"


def is_autostart_enabled(
    platform_name: Optional[str] = None,
    home: Optional[Path] = None,
    appdata: Optional[Path] = None,
) -> bool:
    """Return True if LocalFlow is configured to start automatically at login."""
    return autostart_entry_path(platform_name=platform_name, home=home, appdata=appdata).is_file()


def _run_windows_shortcut_batch(specs: list[dict]) -> list[str]:
    """Create one or more Windows `.lnk` shortcuts in a single hidden PowerShell call."""
    if not specs:
        return []

    ps_script = r"""
$ErrorActionPreference = 'Stop'
$raw = [Console]::In.ReadToEnd()
$payload = $raw | ConvertFrom-Json
$items = @($payload.items)
$shell = New-Object -ComObject WScript.Shell
foreach ($item in $items) {
    $lnkPath = [string]$item.path
    $parent = Split-Path -Parent $lnkPath
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $sc = $shell.CreateShortcut($lnkPath)
    $sc.TargetPath = [string]$item.target
    if ($item.arguments) { $sc.Arguments = [string]$item.arguments } else { $sc.Arguments = '' }
    if ($item.working_dir) { $sc.WorkingDirectory = [string]$item.working_dir }
    if ($item.description) { $sc.Description = [string]$item.description }
    if ($item.icon) { $sc.IconLocation = [string]$item.icon }
    $sc.Save()
}
"""
    kwargs: dict = {
        "input": json.dumps({"items": specs}),
        "text": True,
        "capture_output": True,
        "timeout": 25,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        **kwargs,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"PowerShell shortcut creation failed: {err}")
    return [str(s["path"]) for s in specs]


def _format_args(prefix: list[str], extra: list[str]) -> str:
    parts = [*prefix, *extra]
    return " ".join(f'"{p}"' if " " in p else p for p in parts)


def _write_linux_desktop_entry(
    path: Path,
    *,
    name: str,
    comment: str,
    exec_cmd: str,
    icon: str,
    wm_class: Optional[str] = None,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "[Desktop Entry]",
        "Version=1.0",
        "Type=Application",
        f"Name={name}",
        f"Comment={comment}",
        f"Exec={exec_cmd}",
        f"Icon={icon}",
        "Terminal=false",
        "Categories=Audio;AudioVideo;Utility;",
        "Keywords=dictation;voice;speech;tts;whisper;localflow;",
    ]
    if wm_class:
        lines.append(f"StartupWMClass={wm_class}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def set_autostart(
    enabled: bool,
    *,
    platform_name: Optional[str] = None,
    home: Optional[Path] = None,
    appdata: Optional[Path] = None,
    data_dir: Optional[Path] = None,
) -> dict:
    """Enable or disable automatic launch at user login."""
    plat = _effective_platform(platform_name)
    home_dir = Path(home) if home is not None else Path.home()
    entry = autostart_entry_path(platform_name=plat, home=home_dir, appdata=appdata)

    if not enabled:
        removed = False
        if entry.is_file():
            entry.unlink(missing_ok=True)
            removed = True
        return {"enabled": False, "path": str(entry), "removed": removed}

    icons = ensure_icon_files(data_dir)
    launcher_exe, prefix_args = find_gui_launcher(platform_name=plat)

    if plat == "win32":
        icon_loc = f"{icons['ico']},0" if icons.get("ico") else f"{launcher_exe},0"
        _run_windows_shortcut_batch(
            [
                {
                    "path": str(entry),
                    "target": launcher_exe,
                    "arguments": _format_args(prefix_args, []),
                    "working_dir": str(home_dir),
                    "icon": icon_loc,
                    "description": "LocalFlow — Dictation & Read-Aloud Desktop App",
                }
            ]
        )
    elif plat == "darwin":
        entry.parent.mkdir(parents=True, exist_ok=True)
        plist_data = {
            "Label": MACOS_LAUNCH_AGENT_LABEL,
            "ProgramArguments": [launcher_exe, *prefix_args],
            "RunAtLoad": True,
            "KeepAlive": False,
            "WorkingDirectory": str(home_dir),
            "StandardOutPath": str((data_dir or CONFIG_DIR) / "agent.log"),
            "StandardErrorPath": str((data_dir or CONFIG_DIR) / "agent.log"),
        }
        with open(entry, "wb") as fh:
            plistlib.dump(plist_data, fh)
    else:
        exec_cmd = " ".join([launcher_exe, *prefix_args])
        _write_linux_desktop_entry(
            entry,
            name=APP_NAME,
            comment="LocalFlow — Dictation & Read-Aloud Desktop App",
            exec_cmd=exec_cmd,
            icon="localflow",
            wm_class="localflow-pill",
        )

    return {"enabled": True, "path": str(entry)}


def is_desktop_app_installed(
    *,
    platform_name: Optional[str] = None,
    home: Optional[Path] = None,
    appdata: Optional[Path] = None,
    data_dir: Optional[Path] = None,
) -> bool:
    """Fast filesystem check for whether Start Menu / desktop shortcuts exist."""
    plat = _effective_platform(platform_name)
    home_dir = Path(home) if home is not None else Path.home()
    cfg_dir = Path(data_dir) if data_dir is not None else CONFIG_DIR

    if plat == "win32":
        paths = windows_start_menu_paths(appdata=appdata)
        return paths["main"].is_file() and (cfg_dir / "localflow.ico").is_file()
    if plat == "linux":
        return (home_dir / ".local" / "share" / "applications" / "localflow.desktop").is_file()
    return (cfg_dir / "localflow.png").is_file()


def install_desktop_app(
    *,
    autostart: Optional[bool] = None,
    platform_name: Optional[str] = None,
    home: Optional[Path] = None,
    appdata: Optional[Path] = None,
    data_dir: Optional[Path] = None,
    update_config: bool = True,
) -> dict:
    """Install OS-native Start Menu / desktop app entries and custom icon."""
    plat = _effective_platform(platform_name)
    home_dir = Path(home) if home is not None else Path.home()
    icons = ensure_icon_files(data_dir)
    launcher_exe, prefix_args = find_gui_launcher(platform_name=plat)
    created: list[str] = []

    if plat == "win32":
        paths = windows_start_menu_paths(appdata=appdata)
        icon_loc = f"{icons['ico']},0" if icons.get("ico") else f"{launcher_exe},0"

        # Remove legacy console-era shortcut so Start Menu search stays clean.
        for legacy_key in ("legacy_agent", "legacy_folder_main"):
            legacy = paths[legacy_key]
            if legacy.is_file():
                try:
                    legacy.unlink()
                except OSError:
                    pass

        specs = [
            {
                "path": str(paths["main"]),
                "target": launcher_exe,
                "arguments": _format_args(prefix_args, []),
                "working_dir": str(home_dir),
                "icon": icon_loc,
                "description": "LocalFlow — Dictation & Read-Aloud Desktop App",
            },
            {
                "path": str(paths["color_picker"]),
                "target": launcher_exe,
                "arguments": _format_args(prefix_args, ["--color-picker"]),
                "working_dir": str(home_dir),
                "icon": icon_loc,
                "description": "Customize LocalFlow GPU Pill Colors & Optical Chords",
            },
            {
                "path": str(paths["recovery"]),
                "target": launcher_exe,
                "arguments": _format_args(prefix_args, ["--recover"]),
                "working_dir": str(home_dir),
                "icon": icon_loc,
                "description": "LocalFlow Recording Recovery & Transcript History",
            },
            {
                "path": str(paths["pill_demo"]),
                "target": launcher_exe,
                "arguments": _format_args(prefix_args, ["--pill-demo"]),
                "working_dir": str(home_dir),
                "icon": icon_loc,
                "description": "Preview the LocalFlow Native GPU Shader Pill",
            },
        ]
        created.extend(_run_windows_shortcut_batch(specs))

    elif plat == "linux":
        icon_dest = home_dir / ".local" / "share" / "icons" / "hicolor" / "256x256" / "apps" / "localflow.png"
        icon_dest.parent.mkdir(parents=True, exist_ok=True)
        if icons.get("png") and Path(icons["png"]).is_file():
            shutil.copy2(icons["png"], icon_dest)
            created.append(str(icon_dest))

        apps_dir = home_dir / ".local" / "share" / "applications"
        # Clean up legacy Terminal=true desktop files from older installs
        for legacy_name in ("localflow-agent.desktop", "localflow-recover.desktop"):
            legacy = apps_dir / legacy_name
            if legacy.is_file():
                try:
                    legacy.unlink()
                except OSError:
                    pass

        base_cmd = " ".join([launcher_exe, *prefix_args])
        entries = [
            (
                apps_dir / "localflow.desktop",
                APP_NAME,
                "LocalFlow — System-Wide Dictation & Highlight-to-TTS",
                base_cmd,
                "localflow-pill",
            ),
            (
                apps_dir / "localflow-color-picker.desktop",
                "LocalFlow Color Picker",
                "Customize LocalFlow GPU Pill Colors & Optical Chords",
                f"{base_cmd} --color-picker",
                None,
            ),
            (
                apps_dir / "localflow-recovery.desktop",
                "LocalFlow Recovery",
                "LocalFlow Failed Recording Recovery & Transcript History",
                f"{base_cmd} --recover",
                None,
            ),
        ]
        for entry_path, name, comment, cmd, wm_class in entries:
            _write_linux_desktop_entry(
                entry_path,
                name=name,
                comment=comment,
                exec_cmd=cmd,
                icon="localflow",
                wm_class=wm_class,
            )
            created.append(str(entry_path))

    autostart_result = None
    if autostart is not None:
        autostart_result = set_autostart(
            autostart,
            platform_name=plat,
            home=home_dir,
            appdata=appdata,
            data_dir=data_dir,
        )

    if update_config:
        cfg = _load_config_file()
        if cfg.pop("desktop_app_opted_out", None) is not None:
            _save_config_file(cfg)

    return {
        "platform": plat,
        "launcher": launcher_exe,
        "icon": str(icons.get("ico") or icons.get("png") or ""),
        "created": created,
        "autostart": autostart_result,
    }


def uninstall_desktop_app(
    *,
    platform_name: Optional[str] = None,
    home: Optional[Path] = None,
    appdata: Optional[Path] = None,
    update_config: bool = True,
) -> dict:
    """Remove Start Menu / desktop entries and autostart registration."""
    plat = _effective_platform(platform_name)
    home_dir = Path(home) if home is not None else Path.home()
    removed: list[str] = []

    if plat == "win32":
        paths = windows_start_menu_paths(appdata=appdata)
        for key in ("main", "color_picker", "recovery", "pill_demo", "legacy_agent", "legacy_folder_main"):
            p = paths[key]
            if p.is_file():
                p.unlink(missing_ok=True)
                removed.append(str(p))
        folder = paths["folder"]
        if folder.is_dir():
            try:
                folder.rmdir()
                removed.append(str(folder))
            except OSError:
                pass
    elif plat == "linux":
        apps_dir = home_dir / ".local" / "share" / "applications"
        candidates = [
            apps_dir / "localflow.desktop",
            apps_dir / "localflow-color-picker.desktop",
            apps_dir / "localflow-recovery.desktop",
            apps_dir / "localflow-agent.desktop",
            apps_dir / "localflow-recover.desktop",
            home_dir / ".local" / "share" / "icons" / "hicolor" / "256x256" / "apps" / "localflow.png",
        ]
        for p in candidates:
            if p.is_file():
                p.unlink(missing_ok=True)
                removed.append(str(p))

    auto_entry = autostart_entry_path(platform_name=plat, home=home_dir, appdata=appdata)
    if auto_entry.is_file():
        auto_entry.unlink(missing_ok=True)
        removed.append(str(auto_entry))

    if update_config:
        cfg = _load_config_file()
        cfg["desktop_app_opted_out"] = True
        _save_config_file(cfg)

    return {"platform": plat, "removed": removed}


def ensure_desktop_app_installed(quiet: bool = False) -> Optional[dict]:
    """Automatically install Start Menu / desktop integration on first run.

    Ensures users who installed via `pip install` or `uv tool install` (where
    PEP 517 wheels cannot execute post-install hooks) still get first-class
    Start Menu / `.desktop` integration automatically on first launch.

    Respects `LOCALFLOW_NO_DESKTOP_INSTALL=1` and explicit `--uninstall-app`.
    """
    if os.getenv("LOCALFLOW_NO_DESKTOP_INSTALL", "").strip().lower() in ("1", "true", "yes", "on"):
        return None
    if is_desktop_app_installed():
        return None
    cfg = _load_config_file()
    if cfg.get("desktop_app_opted_out"):
        return None

    try:
        result = install_desktop_app(update_config=False)
        if not quiet and result.get("created"):
            if sys.platform == "win32":
                log_info("Registered LocalFlow in the Windows Start Menu (search 'LocalFlow').")
            elif sys.platform == "linux":
                log_info("Registered LocalFlow desktop launcher (~/.local/share/applications/localflow.desktop).")
        return result
    except Exception as exc:
        log_warning(f"Could not auto-register desktop app shortcuts: {exc}")
        return None
