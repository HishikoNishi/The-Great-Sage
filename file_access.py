"""User-approved, read-only folder access for voice-driven file lookup."""
import json
import logging
import os
from pathlib import Path

from config import APPROVED_FOLDERS_FILE

logger = logging.getLogger("great_sage.file_access")


def approved_folders():
    try:
        data = json.loads(Path(APPROVED_FOLDERS_FILE).read_text(encoding="utf-8"))
        return [Path(p).resolve() for p in data if Path(p).is_dir()]
    except (OSError, ValueError, TypeError):
        return []


def choose_folder():
    """Let the user explicitly select a folder and persist that grant."""
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    try:
        selected = filedialog.askdirectory(title="Allow Great Sage to search this folder")
    finally:
        root.destroy()
    if not selected:
        return False
    path = Path(selected).resolve()
    grants = {str(p) for p in approved_folders()}
    grants.add(str(path))
    Path(APPROVED_FOLDERS_FILE).write_text(json.dumps(sorted(grants), indent=2), encoding="utf-8")
    return True


def find_and_open(query: str):
    """Search only approved folders and open a single confirmed result."""
    from ctypes import windll

    terms = Path(query.strip().strip('"')).name.lower()
    if not terms:
        return False
    matches = []
    for root in approved_folders():
        for current, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = [d for d in dirs if not (Path(current) / d).is_symlink()]
            for name in files:
                if terms in name.lower():
                    candidate = (Path(current) / name).resolve()
                    try:
                        candidate.relative_to(root)
                    except ValueError:
                        continue
                    matches.append(candidate)
                    if len(matches) >= 100:
                        break
            if len(matches) >= 100:
                break
    if not matches:
        return False
    if len(matches) > 1:
        options = "\n".join(f"{i + 1}. {p}" for i, p in enumerate(matches[:12]))
        answer = windll.user32.MessageBoxW(0, f"Found several files:\n\n{options}\n\nOpen the first result?", "Choose a file", 0x24 | 0x100)
        if answer != 6:
            return False
    else:
        answer = windll.user32.MessageBoxW(0, f"Open this file?\n\n{matches[0]}", "Confirm file access", 0x24 | 0x100)
        if answer != 6:
            return False
    os.startfile(str(matches[0]))
    return True
