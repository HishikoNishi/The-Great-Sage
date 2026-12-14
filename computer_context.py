"""Small, local-only snapshot of the user's desktop for context-aware commands."""
import ctypes
import logging
from pathlib import Path

import psutil

logger = logging.getLogger("great_sage.computer_context")


def describe_computer() -> str:
    """Return foreground app, running app names, and storage overview; never file contents."""
    parts = []
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        title_buffer = ctypes.create_unicode_buffer(512)
        ctypes.windll.user32.GetWindowTextW(hwnd, title_buffer, len(title_buffer))
        if title_buffer.value:
            parts.append(f"Foreground window: {title_buffer.value[:160]}")
    except Exception:
        pass

    try:
        names = set()
        for proc in psutil.process_iter(["name"]):
            name = proc.info.get("name") or ""
            if name.lower().endswith(".exe") and not name.lower() in {"svchost.exe", "runtimebroker.exe"}:
                names.add(Path(name).stem)
        parts.append("Running applications: " + ", ".join(sorted(names)[:35]))
    except Exception as exc:
        logger.debug("Could not enumerate running apps: %s", exc)

    try:
        disk = psutil.disk_usage(Path.home().anchor or "C:\\")
        parts.append(f"System drive free space: {disk.free // (1024**3)} GB")
    except Exception:
        pass

    try:
        from file_access import approved_folders
        folders = [str(path) for path in approved_folders()]
        if folders:
            parts.append("User-approved file search folders: " + "; ".join(folders))
    except Exception:
        pass

    return "\n".join(parts)[:3500]
