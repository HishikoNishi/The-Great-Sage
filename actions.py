import os
import subprocess
import pyautogui
from typing import Any, Dict, Union
import logging
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

logger = logging.getLogger("great_sage.actions")

class ActionExecutor:
    """Executes whitelisted keyboard and mouse actions."""

    def __init__(self):
        # Pre-defined app paths or shortcuts are now in app_registry.json and handled by AppResolver
        from resolver import resolver, ClarificationRequired
        self.resolver = resolver
        self.ClarificationRequired = ClarificationRequired


    def execute(self, action_name: str, params: Dict[str, Any]) -> bool:
        """Dispatch to the correct whitelisted action."""
        method_name = f"_{action_name}"
        if hasattr(self, method_name):
            try:
                method = getattr(self, method_name)
                return method(**params)
            except Exception as e:
                logger.error(f"Error executing action {action_name}: {e}")
                return False
        else:
            logger.warning(f"Action {action_name} is not whitelisted.")
            return False

    def _open_app(self, app_name: str = None, url: str = None) -> bool:
        """Open an application by name or a URL in the default browser."""
        if url:
            try:
                os.startfile(url)
                return True
            except Exception as e:
                logger.error(f"Failed to open URL {url}: {e}")
                return False

        if not app_name:
            logger.warning("_open_app called without app_name or url")
            return False

        # Use the resolver to get the resolved app NAME (the key in the registry)
        resolution = self.resolver.resolve(app_name)

        if isinstance(resolution, str):
            # resolution is the KEY (e.g. "Riot Client")
            # Look up the actual executable path in the registry
            app_data = self.resolver.registry.get(resolution)
            if app_data and isinstance(app_data, dict) and "path" in app_data:
                app_path = app_data["path"]
                try:
                    os.startfile(app_path)
                    return True
                except Exception as e:
                    logger.error(f"Failed to start app {resolution} at path {app_path}: {e}")
                    return False
            else:
                logger.error(f"Resolved name {resolution} not found in registry or missing path.")
                return False
        elif isinstance(resolution, self.ClarificationRequired):
            # Ambiguity detected: return False to trigger clarification flow in main.py
            logger.info(f"Clarification required for app {app_name}")
            return "CLARIFICATION_REQUIRED"
        else:
            # Not found (None)
            logger.warning(f"App {app_name} could not be resolved")
            return False

    def _type_text(self, text: str) -> bool:
        """Type text using pyautogui."""
        pyautogui.write(text)
        return True

    def _press_keys(self, keys: list) -> bool:
        """Press a combination of keys."""
        pyautogui.hotkey(*keys)
        return True

    def _move_mouse(self, x: int, y: int) -> bool:
        """Move mouse to coordinates."""
        pyautogui.moveTo(x, y)
        return True

    def _click(self, x: int, y: int, button: str = "left") -> bool:
        """Click at coordinates."""
        pyautogui.click(x, y, button=button)
        return True

    def _scroll(self, amount: int) -> bool:
        """Scroll the mouse wheel."""
        pyautogui.scroll(amount)
        return True

    def _volume(self, key: str = None, level: float = None) -> bool:
        """Set master volume to an exact percent or use media-key adjustments."""
        if level is not None:
            try:
                percent = float(level)
            except (TypeError, ValueError):
                return False
            if not 0 <= percent <= 100:
                logger.warning("Ignoring volume level outside 0..100: %s", level)
                return False
            try:
                from ctypes import POINTER, cast
                from comtypes import CLSCTX_ALL
                from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

                device = AudioUtilities.GetSpeakers()
                endpoint = getattr(device, "EndpointVolume", None)
                if endpoint is None:
                    endpoint = cast(
                        device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None),
                        POINTER(IAudioEndpointVolume),
                    )
                endpoint.SetMasterVolumeLevelScalar(percent / 100.0, None)
                return True
            except ImportError:
                logger.error("Exact volume control requires pycaw; install project requirements.")
                return False
            except Exception as exc:
                logger.error("Could not set master volume: %s", exc)
                return False

        allowed = {"up", "down", "mute"}
        if key not in allowed:
            return False
        pyautogui.press({"up": "volumeup", "down": "volumedown", "mute": "volumemute"}[key])
        return True

    def _media(self, key: str) -> bool:
        allowed = {"playpause", "nexttrack", "prevtrack"}
        if key not in allowed:
            return False
        pyautogui.press(key)
        return True

    def _screenshot(self) -> bool:
        """Save a screenshot to the user's Pictures/Screenshots directory."""
        try:
            folder = Path.home() / "Pictures" / "Screenshots"
            folder.mkdir(parents=True, exist_ok=True)
            filename = f"GreatSage-{datetime.now():%Y%m%d-%H%M%S}.png"
            pyautogui.screenshot().save(folder / filename)
            logger.info("Screenshot saved to %s", folder / filename)
            return True
        except Exception as exc:
            logger.error("Could not capture screenshot: %s", exc)
            return False

    def _show_desktop(self) -> bool:
        pyautogui.hotkey("win", "d")
        return True

    def _open_settings(self, page: str = "") -> bool:
        allowed = {"", "display", "sound", "bluetooth", "network"}
        if page not in allowed:
            return False
        target = "ms-settings:" if not page else f"ms-settings:{page}"
        try:
            os.startfile(target)
            return True
        except Exception as exc:
            logger.error("Could not open Windows Settings: %s", exc)
            return False

    def _grant_folder_access(self) -> bool:
        from file_access import choose_folder
        return choose_folder()

    def _find_file(self, query: str) -> bool:
        from file_access import find_and_open
        return find_and_open(query)

    def _web_search(self, query: str) -> bool:
        """Open a web search for the user's explicit query in the default browser."""
        query = " ".join(str(query or "").split()).strip()
        if not query:
            logger.warning("Ignoring an empty web search query")
            return False
        try:
            os.startfile(f"https://duckduckgo.com/?q={quote_plus(query)}")
            logger.info("Opened web search for query (%s characters)", len(query))
            return True
        except Exception as exc:
            logger.error("Could not open web search: %s", exc)
            return False

    def _system_cmd(self, cmd: str) -> bool:
        """Execute a whitelisted system shell command."""
        try:
            subprocess.run(cmd, shell=True, check=True)
            return True
        except subprocess.CalledProcessError as e:
            logger.error(f"System command failed: {e}")
            return False

# Singleton instance
executor = ActionExecutor()
