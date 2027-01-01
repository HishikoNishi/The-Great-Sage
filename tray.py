import pystray
from PIL import Image, ImageDraw
import threading
import logging
from typing import Callable

logger = logging.getLogger("great_sage.tray")

class TrayManager:
    """Manages the system tray icon and control menu."""

    def __init__(
        self,
        on_listen: Callable,
        on_pause: Callable,
        on_quit: Callable,
        on_menu_click: Callable | None = None,
        on_settings: Callable | None = None,
        on_history: Callable | None = None,
        on_screen_assist: Callable | None = None,
        on_hide_visual_gallery: Callable | None = None,
    ):
        self.on_listen = on_listen
        self.on_pause = on_pause
        self.on_quit = on_quit
        self.on_menu_click = on_menu_click
        self.on_settings = on_settings
        self.on_history = on_history
        self.on_screen_assist = on_screen_assist
        self.on_hide_visual_gallery = on_hide_visual_gallery
        self.icon = None
        self.running = False

    def create_image(self):
        """Create a simple icon image (white circle on black bg)."""
        width, height = 64, 64
        image = Image.new('RGB', (width, height), color=(0, 0, 0))
        dc = ImageDraw.Draw(image)
        dc.ellipse([10, 10, 54, 54], fill=(255, 255, 255))
        return image

    def start(self):
        """Launches the tray icon in a separate thread."""
        menu = pystray.Menu(
            pystray.MenuItem("Listen now", self._on_listen_clicked, default=True),
            pystray.MenuItem("Solve selected screen area", self._on_screen_assist_clicked),
            pystray.MenuItem("Hide related images / core", self._on_hide_visual_gallery_clicked),
            pystray.MenuItem("Pause / Resume", self._on_pause_clicked),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Settings", self._on_settings_clicked),
            pystray.MenuItem("Conversation history", self._on_history_clicked),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self._on_quit_clicked),
        )

        self.icon = pystray.Icon("Great Sage", self.create_image(), "Great Sage", menu)

        # Run in a thread so it doesn't block main.py
        self.thread = threading.Thread(target=self.icon.run)
        self.thread.daemon = True
        self.thread.start()
        self.running = True
        logger.info("System tray icon started.")

    def _menu_action(self, action: Callable):
        if self.on_menu_click:
            self.on_menu_click()
        action()

    def _on_listen_clicked(self, icon, item):
        self._menu_action(self.on_listen)

    def _on_screen_assist_clicked(self, icon, item):
        if self.on_screen_assist:
            self._menu_action(self.on_screen_assist)

    def _on_hide_visual_gallery_clicked(self, icon, item):
        if self.on_hide_visual_gallery:
            self._menu_action(self.on_hide_visual_gallery)

    def _on_pause_clicked(self, icon, item):
        self._menu_action(self.on_pause)

    def _on_quit_clicked(self, icon, item):
        self._menu_action(self.on_quit)

    def _on_settings_clicked(self, icon, item):
        if self.on_settings:
            self._menu_action(self.on_settings)

    def _on_history_clicked(self, icon, item):
        if self.on_history:
            self._menu_action(self.on_history)

    def stop(self):
        """Stop the tray icon."""
        if self.icon:
            self.icon.stop()
        self.running = False
