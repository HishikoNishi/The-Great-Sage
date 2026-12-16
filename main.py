import threading
import time
import logging
import os
import sys
import atexit
import copy
import queue
from pynput import keyboard
from config import HOTKEY, LOG_FILE
from stt import stt
from brain import brain
from intents import registry
from actions import executor
from overlay import overlay
from tray import TrayManager
from audio import play_audio

# Logging Setup
for _console_stream in (sys.stdout, sys.stderr):
    if hasattr(_console_stream, "reconfigure"):
        try:
            _console_stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (OSError, ValueError):
            pass

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8", errors="backslashreplace"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("great_sage.main")

def global_exception_handler(exctype, value, traceback):
    import traceback as tb
    logger.error("[PROCESS_TRACE] UNCAUGHT EXCEPTION")
    logger.error("".join(tb.format_exception(exctype, value, traceback)))

sys.excepthook = global_exception_handler

def thread_exception_handler(args):
    import traceback as tb
    logger.error("[PROCESS_TRACE] UNCAUGHT THREAD EXCEPTION")
    logger.error(f"Thread: {args.thread.name} (ID={args.thread.ident})")
    logger.error(f"Exception: {args.exc_type.__name__}: {args.exc_value}")
    logger.error("".join(tb.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))

threading.excepthook = thread_exception_handler

def on_exit():
    logger.info("[PROCESS_TRACE] atexit handler executed")

atexit.register(on_exit)

logger.info(f"[PROCESS_TRACE] main.py started, pid={os.getpid()}")
logger.info(f"[PROCESS_TRACE] main thread={threading.current_thread().name} (ID={threading.get_ident()})")

class GreatSageApp:
    def __init__(self):
        self.is_listening = False
        self._listen_lock = threading.Lock()
        self.is_paused = False
        self.stop_requested = threading.Event()
        self.overlay_thread = None
        self._answer_panel_queue = queue.Queue()
        self._answer_panel_lock = threading.Lock()
        self._answer_panel_thread = None
        overlay.ui_command_handler = self.handle_ui_command

        # Pending clarification state
        self.pending_candidates = None # List[str]
        self.pending_timestamp = 0

        # Initialize Tray

        self.tray = TrayManager(
            on_listen=self.trigger_listen,
            on_pause=self.toggle_pause,
            on_quit=self.quit_app,
            on_menu_click=lambda: overlay.play_ui_sfx("interfaceClick"),
            on_settings=self.open_settings_window,
            on_history=self.open_history_window,
            on_screen_assist=self.trigger_screen_assist,
        )

    def _launch_tray_window(self, title, build):
        def run_window():
            import tkinter as tk
            from tkinter import ttk
            root = tk.Tk()
            root.title(title)
            root.resizable(False, False)
            root.attributes("-topmost", True)
            build(root, tk, ttk)
            root.mainloop()
        threading.Thread(target=run_window, daemon=True).start()

    def show_answer_panel(self, answer):
        """Show a selectable, copyable answer card beside the centered Sage core."""
        self._answer_panel_queue.put(str(answer))
        with self._answer_panel_lock:
            if self._answer_panel_thread and self._answer_panel_thread.is_alive():
                return
            self._answer_panel_thread = threading.Thread(target=self._run_answer_panel, daemon=True)
            self._answer_panel_thread.start()

    def _run_answer_panel(self):
        import tkinter as tk
        from tkinter import ttk
        import pyautogui

        screen_w, screen_h = pyautogui.size()
        panel_w = min(440, max(300, screen_w // 3))
        panel_h = min(520, max(360, screen_h - 80))
        panel_x = max(8, screen_w // 2 - 200 - panel_w - 28)
        panel_y = max(20, (screen_h - panel_h) // 2)

        root = tk.Tk()
        root.title("Great Sage — Answer")
        root.geometry(f"{panel_w}x{panel_h}+{panel_x}+{panel_y}")
        root.minsize(280, 320)
        root.configure(bg="#0b1020")
        root.attributes("-topmost", True)

        title = tk.Label(
            root, text="GREAT SAGE  ·  ANSWER", anchor="w",
            bg="#11182a", fg="#91f2df", font=("Segoe UI", 10, "bold"), padx=16, pady=14,
        )
        title.pack(fill="x")
        answer_box = tk.Text(
            root, wrap="word", padx=16, pady=14, bd=0,
            bg="#0f1524", fg="#eef2ff", insertbackground="#eef2ff",
            font=("Segoe UI", 11), spacing1=2, spacing3=5,
        )
        answer_box.pack(fill="both", expand=True, padx=10, pady=(10, 6))

        status = tk.StringVar(value="Select text or copy the full answer.")
        tk.Label(root, textvariable=status, anchor="w", bg="#0b1020", fg="#9aa6bd",
                 font=("Segoe UI", 9), padx=12).pack(fill="x", pady=(0, 8))
        buttons = ttk.Frame(root, padding=(10, 0, 10, 12))
        buttons.pack(fill="x")

        def copy_answer():
            text = answer_box.get("1.0", "end-1c")
            root.clipboard_clear()
            root.clipboard_append(text)
            root.update_idletasks()
            status.set("Copied to clipboard.")
            root.after(1800, lambda: status.set("Select text or copy the full answer."))

        ttk.Button(buttons, text="COPY ANSWER", command=copy_answer).pack(side="left")
        ttk.Button(buttons, text="CLOSE", command=root.withdraw).pack(side="right")
        root.protocol("WM_DELETE_WINDOW", root.withdraw)

        def receive_updates():
            try:
                while True:
                    answer = self._answer_panel_queue.get_nowait()
                    answer_box.delete("1.0", "end")
                    answer_box.insert("1.0", answer)
                    status.set("Select text or copy the full answer.")
                    root.deiconify()
                    root.lift()
            except queue.Empty:
                pass
            root.after(120, receive_updates)

        receive_updates()
        root.mainloop()

    def ask_screen_answer_style(self):
        preference = ""
        for attempt in range(2):
            overlay.set_mode("listening")
            prompt = (
                "Bunseki, choose how I should explain this: say 'simple' or 'detailed'."
                if attempt == 0 else
                "I didn't catch that. Please say 'simple' or 'detailed'."
            )
            overlay.set_caption(prompt)
            logger.info("Listening for simple/detailed preference, attempt %s of 2.", attempt + 1)
            # Keep the listening prompt open long enough for the user to react;
            # the longer silence tail also avoids clipping short answers like "simple".
            heard = stt.record_and_transcribe(
                max_duration=15,
                initial_silence_timeout=12,
                silence_stop_seconds=2.5,
            ) or ""
            normalized = heard.lower().strip()
            logger.info("Screen answer style input %s: %s", attempt + 1, heard or "<no speech>")
            if "detailed" in normalized or "step by step" in normalized or "thorough" in normalized:
                preference = "detailed"
                break
            if "simple" in normalized or "brief" in normalized:
                preference = "simple"
                break
        overlay.set_mode("thinking")
        overlay.set_caption("Analyzing the selected area...")
        preference = preference or "simple"
        logger.info("Selected screen answer style: %s", preference)
        return preference

    def open_settings_window(self):
        settings = overlay.load_visual_settings()
        def build(root, tk, ttk):
            root.geometry("360x250")
            tk.Label(root, text="GREAT SAGE SETTINGS", font=("Segoe UI", 12, "bold")).pack(pady=(16, 8))
            controls = {}
            for key, title, low, high in [
                ("coreSize", "Core size", 120, 260),
                ("ringCount", "Planetary rings", 1, 3),
                ("starDensity", "Star density", 10, 100),
            ]:
                frame = ttk.Frame(root, padding=(20, 4))
                frame.pack(fill="x")
                ttk.Label(frame, text=title, width=16).pack(side="left")
                value = tk.IntVar(value=settings[key])
                ttk.Scale(frame, from_=low, to=high, variable=value, orient="horizontal").pack(side="left", fill="x", expand=True)
                controls[key] = value
            def save():
                overlay.set_visual_settings({key: value.get() for key, value in controls.items()})
                root.destroy()
            ttk.Button(root, text="Save", command=save).pack(pady=14)
        self._launch_tray_window("Great Sage Settings", build)

    def open_history_window(self):
        rows = overlay.load_conversation_history()[-100:]
        def build(root, tk, ttk):
            root.geometry("560x420")
            tk.Label(root, text="CONVERSATION HISTORY", font=("Segoe UI", 12, "bold")).pack(pady=10)
            frame = ttk.Frame(root, padding=12)
            frame.pack(fill="both", expand=True)
            listing = tk.Listbox(frame, activestyle="none", font=("Segoe UI", 10))
            scrollbar = ttk.Scrollbar(frame, orient="vertical", command=listing.yview)
            listing.configure(yscrollcommand=scrollbar.set)
            listing.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")
            for row in rows:
                stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(row.get("at", 0)))
                listing.insert("end", f"{stamp}  {row.get('role', 'Sage')}: {row.get('text', '')}")
            ttk.Button(root, text="Clear history", command=lambda: (overlay.clear_conversation_history(), listing.delete(0, "end"))).pack(pady=(0, 12))
        self._launch_tray_window("Great Sage History", build)

    def handle_failure(self, error_msg: str, speak: bool = True):
        """Consistent failure feedback: visual glitch + spoken Japanese response."""
        logger.info(f"Handling failure: {error_msg}")
        overlay.show()
        time.sleep(0.1)
        logger.info("[UI_TRACE] failure: before set_mode")
        overlay.set_mode('speaking')
        logger.info("[UI_TRACE] failure: after set_mode")

        logger.info("[UI_TRACE] failure: before set_caption")
        overlay.set_caption(error_msg)
        logger.info(f"[UI_TRACE] failure: after set_caption (text={error_msg})")

        try:
            overlay.trigger_failure()
            # Force caption again in case trigger_failure resets the DOM or state
            overlay.set_caption(error_msg)
        except Exception:
            pass

        if not speak:
            # Leave the core visible with the failure caption until the session's
            # finally block finishes; hiding here made it vanish mid-response.
            return
        
        # Attempt spoken feedback
        try:
            from translate import to_great_sage_japanese
            from tts import synthesize_great_sage_voice
            
            failure_text = "I was unable to complete that action."
            japanese_text = to_great_sage_japanese(failure_text)
            audio_path = synthesize_great_sage_voice(japanese_text)
            
            # Synchronize failure audio
            current_gen_id = time.time()
            logger.info(f"[UI_TRACE] failure: generated ID {current_gen_id}")
            event = overlay.register_audio_event(str(current_gen_id))
            logger.info("[UI_TRACE] failure: registered audio event")
            
            logger.info("[UI_TRACE] failure: before play_voice_line")
            overlay.play_voice_line(str(audio_path), str(current_gen_id))
            logger.info(f"[UI_TRACE] failure: play_voice_line called with ID {current_gen_id}")
            
            logger.info(f"[UI_TRACE] failure: waiting for AUDIO_ENDED id={current_gen_id}")
            completed = event.wait(timeout=30)
            
            if completed:
                logger.info(f"[UI_TRACE] failure: AUDIO_ENDED received id={current_gen_id}")
                logger.info("[UI_TRACE] failure: before hide")
                overlay.hide()
                logger.info("[UI_TRACE] failure: after hide")
            else:
                logger.error(f"[UI_TRACE] failure: audio event timeout for ID {current_gen_id}")
            
            overlay.clear_audio_event(str(current_gen_id))
            logger.info("[UI_TRACE] failure: cleared audio event")
            
        except Exception as e:
            logger.exception(f"Failure voice pipeline failed: {e}")
    def trigger_listen(self):
        """Triggered by hotkey or tray menu."""
        if self.is_paused:
            logger.info("Assistant is paused. Ignoring trigger.")
            return

        with self._listen_lock:
            if self.is_listening:
                logger.info("Listen request ignored: a session is already active.")
                return
            self.is_listening = True
            self.stop_requested.clear()
            threading.Thread(target=self.listen_loop, daemon=True).start()

    def trigger_screen_assist(self):
        """Start screen assistance directly from the tray without relying on speech recognition."""
        if self.is_paused:
            logger.info("Assistant is paused. Ignoring screen-assist trigger.")
            return
        with self._listen_lock:
            if self.is_listening:
                logger.info("Screen-assist request ignored: a session is already active.")
                return
            self.is_listening = True
            self.stop_requested.clear()
            self.pending_candidates = None
            self.pending_timestamp = 0
            threading.Thread(target=self.listen_loop, args=(True,), daemon=True).start()

    def handle_ui_command(self, command):
        command = command.strip().upper()
        logger.info("UI control received: %s", command)
        if command == "LISTEN":
            self.is_paused = False
            self.trigger_listen()
        elif command == "PAUSE":
            self.toggle_pause()
        elif command == "STOP":
            self.stop_requested.set()
            overlay.stop_voice()
            overlay.set_caption("Stopped.")

    def wait_for_audio(self, event, timeout=30):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.stop_requested.is_set():
                return False
            if event.wait(timeout=min(0.1, deadline - time.monotonic())):
                return True
        return False

    @staticmethod
    def speech_timeout(text):
        """Allow longer generated speech enough time to finish in the overlay."""
        return min(180, max(45, int(len(text) * 0.45 + 15)))

    def toggle_pause(self):
        self.is_paused = not self.is_paused
        state = "Paused" if self.is_paused else "Active"
        logger.info(f"Assistant state changed to: {state}")
        overlay.set_caption(f"Assistant {state}")

    def listen_loop(self, forced_screen_assist=False):
        """The core pipeline: STT -> Brain -> Action -> Feedback."""
        start_total = time.time()
        overlay.show() # Core should appear when we start listening
        overlay.set_mode('thinking' if forced_screen_assist else 'listening')
        overlay.set_caption("Preparing screen selection..." if forced_screen_assist else "Listening...")

        # Generation ID to prevent stale AUDIO_ENDED events from hiding new interactions
        current_gen_id = time.time()

        try:
            # 1. STT
            stt_start = time.time()
            if forced_screen_assist:
                text = "Solve the question on my screen"
                stt_duration = 0.0
                logger.info("Screen assistance requested directly from the system tray.")
            else:
                text = stt.record_and_transcribe()
                stt_duration = time.time() - stt_start

            if not text:
                logger.info("No speech detected.")
                logger.info(f"[TIMING] STT recording: {stt_duration:.2f}s")
                return

            logger.info(f"User said: {text}")
            overlay.record_conversation("You", text)
            if self.stop_requested.is_set():
                return
            logger.info(f"[TIMING] STT recording/transcription: {stt_duration:.2f}s")

            # --- Handle Pending Clarification ---
            if self.pending_candidates:
                # Check timeout (30s)
                if time.time() - self.pending_timestamp > 30:
                    logger.info("Clarification timeout. Clearing pending state.")
                    self.pending_candidates = None
                    self.pending_timestamp = 0
                else:
                    # Try to match input against candidates only
                    from rapidfuzz import process, fuzz
                    import re

                    # Preprocess input: strip common filler words and punctuation
                    clean_text = text.lower().strip()
                    clean_text = re.sub(r'^(a\s+|the\s+)', '', clean_text)
                    clean_text = clean_text.strip('.,!? ')

                    yes_words = {"yes", "yeah", "yep", "correct", "right", "open it", "do it", "đúng", "đúng rồi", "ừ", "được"}
                    no_words = {"no", "nope", "cancel", "don't", "do not", "wrong", "không", "hủy"}
                    if clean_text in yes_words:
                        resolved_app = self.pending_candidates[0]
                        logger.info(f"Resolved from candidates: {resolved_app}")
                        self.pending_candidates = None
                        self.pending_timestamp = 0

                        result = {
                            "type": "action",
                            "intent_id": "open_app",
                            "params": {"app_name": resolved_app}
                        }
                    elif clean_text in no_words:
                        self.pending_candidates = None
                        self.pending_timestamp = 0
                        result = {"type": "answer", "text": "Koku, understood. I won't open it. What did you mean to open?"}
                    else:
                        match = process.extractOne(clean_text, self.pending_candidates, scorer=fuzz.WRatio)
                        if match and match[1] >= 65:
                            resolved_app = match[0]
                            self.pending_candidates = None
                            self.pending_timestamp = 0
                            result = {"type": "action", "intent_id": "open_app", "params": {"app_name": resolved_app}}
                        else:
                            logger.info("Clarification reply was not yes/no or an app name: %s", clean_text)
                            self.pending_candidates = None
                            self.pending_timestamp = 0
                            overlay.set_mode('thinking')
                            overlay.set_caption("Thinking...")
                            brain_start = time.time()
                            from computer_context import describe_computer
                            result = brain.classify(text, context=describe_computer())
                            brain_duration = time.time() - brain_start
                            if not result:
                                self.handle_failure("I couldn't tell which one you meant.")
                                return
            else:
                from screen_assist import (
                    is_screen_request, wants_fill, capture_screen_region,
                    answer_from_screen, ScreenCaptureCancelled, ScreenAssistError,
                )
                overlay.set_mode('thinking')
                overlay.set_caption("Thinking...")
                if is_screen_request(text):
                    # Hide the core, let the user crop only the relevant problem, then ask for answer depth.
                    overlay.hide()
                    time.sleep(0.5)
                    try:
                        fill_request = wants_fill(text)
                        capture = capture_screen_region()
                        overlay.show()
                        answer_style = "simple" if fill_request else self.ask_screen_answer_style()
                        screen_answer = answer_from_screen(
                            text, fill=fill_request, capture=capture, answer_style=answer_style,
                        )
                        result = {"type": "answer", "text": screen_answer, "show_answer_panel": True}
                    except ScreenCaptureCancelled:
                        result = {"type": "answer", "text": "Bunseki, screen selection cancelled."}
                    except Exception as exc:
                        logger.exception("On-screen study assistance failed")
                        if isinstance(exc, ScreenAssistError):
                            message = str(exc)
                        else:
                            message = "Bunseki, I couldn't read the current screen. Please try again."
                        result = {"type": "answer", "text": message}
                    finally:
                        overlay.show()
                    overlay.set_mode('thinking')
                else:
                    brain_start = time.time()
                    from computer_context import describe_computer
                    result = brain.classify(text, context=describe_computer())
                    brain_duration = time.time() - brain_start

            if not result:
                logger.error("Brain failed to classify request.")
                self.handle_failure("I'm having trouble thinking right now.")
                self.reset_to_standby()
                return

            if self.stop_requested.is_set():
                return

            # Log brain duration if it was calculated
            if 'brain_duration' in locals():
                logger.info(f"[TIMING] Brain classification: {brain_duration:.2f}s")

            # 3. Resolve & Execute
            if result.get("type") == "action":
                intent_id = result.get("intent_id")
                params = result.get("params", {})

                # Special handling for open_app to use the new resolver
                if intent_id == "open_app" or (intent_id == "open_browser" and not params.get("url")):
                    from resolver import resolver
                    query = params.get("app_name", "")
                    resolution = resolver.resolve(query)

                    if isinstance(resolution, str):
                        # Successful resolution
                        params["app_name"] = resolution
                        # Direct execution and dynamic feedback
                        ok = executor.execute("open_app", params)
                        if ok:
                            overlay.trigger_success()
                            overlay.set_mode('speaking')
                            # Dynamic confirmation voice line
                            conf_text = f"Opening {query}."
                            try:
                                from translate import to_great_sage_japanese
                                from tts import synthesize_great_sage_voice
                                jp_conf = to_great_sage_japanese(conf_text)
                                audio_path = synthesize_great_sage_voice(jp_conf)

                                overlay.set_caption(conf_text)

                                # WAIT FOR AUDIO_ENDED
                                event = overlay.register_audio_event(str(current_gen_id))
                                if hasattr(overlay, '_event_listener_thread') and overlay._event_listener_thread:
                                    logger.info(f"[AUDIO_TRACE] listener_alive={overlay._event_listener_thread.is_alive()}")
                                else:
                                    logger.info(f"[AUDIO_TRACE] listener_alive=UNKNOWN")
                                overlay.play_voice_line(str(audio_path), str(current_gen_id))
                                completed = self.wait_for_audio(event)
                                if not completed:
                                    logger.error("Audio event timeout for confirmation voice.")
                                    # FAILURE PATH: hide and stop
                                    overlay.hide()
                                    overlay.clear_audio_event(str(current_gen_id))
                                    return

                                overlay.clear_audio_event(str(current_gen_id))
                                overlay.hide()
                            except Exception:
                                logger.exception("Dynamic confirmation voice pipeline failed")
                                overlay.hide()
                            return # SUCCESS: prevent fall-through to legacy logic
                        else:
                            self.handle_failure("I couldn't launch the application.")
                            return
                    elif isinstance(resolution, (type(None))):
                        # Not found
                        self.handle_failure(f"I couldn't find an app named {query}.")
                        self.reset_to_standby()
                        return
                    else:
                        # resolution is ClarificationRequired
                        candidates = resolution.candidates
                        logger.info(f"Ambiguity detected: {candidates}")

                        # Speak clarification question
                        if len(candidates) == 1:
                            question_text = f"Bunseki, did you mean to open {candidates[0]}? Say yes to confirm or no to cancel."
                        else:
                            question_text = f"Bunseki, I found several possible apps: {', '.join(candidates[:3])}. Say the one you meant, or say no to cancel."

                        try:
                            from translate import to_great_sage_japanese
                            from tts import synthesize_great_sage_voice
                            japanese_text = to_great_sage_japanese(question_text)
                            audio_path = synthesize_great_sage_voice(japanese_text)

                            overlay.set_caption(question_text)
                            event = overlay.register_audio_event(str(current_gen_id))
                            logger.info(f"[AUDIO_TRACE] wait begin id={str(current_gen_id)}")
                            overlay.play_voice_line(str(audio_path), str(current_gen_id))
                            completed = self.wait_for_audio(event, self.speech_timeout(japanese_text))
                            if not completed:
                                logger.error("Audio event timeout for clarification voice.")
                                overlay.hide()
                                overlay.clear_audio_event(str(current_gen_id))
                                return
                            overlay.clear_audio_event(str(current_gen_id))
                            overlay.hide()
                        except Exception as e:
                            logger.error(f"Clarification voice pipeline failed: {e}")
                            overlay.hide()

                        # Set pending state
                        self.pending_candidates = candidates
                        self.pending_timestamp = time.time()
                        self.reset_to_standby()
                        return

                # Standard Intent Resolution
                intent_cfg = registry.get_intent(intent_id)
                if intent_cfg and intent_id != "open_app":
                    action_name = intent_cfg['action']
                    action_params = copy.deepcopy(intent_cfg.get('params', {}))
                    action_params.update(params)

                    if action_name in {"system_cmd", "screenshot"}:
                        import ctypes
                        command = (
                            f"Run system command: {action_params.get('cmd', '')}"
                            if action_name == "system_cmd"
                            else "Capture the current screen and save it in Pictures\\Screenshots"
                        )
                        answer = ctypes.windll.user32.MessageBoxW(
                            0,
                            f"Great Sage requests permission to:\n\n{command}\n\nContinue?",
                            "Confirm computer action",
                            0x24 | 0x100,
                        )
                        if answer != 6:
                            overlay.set_caption("Action cancelled.")
                            return
                    if self.stop_requested.is_set():
                        return

                    try:
                        action_ok = executor.execute(action_name, action_params)
                        if not action_ok:
                            self.handle_failure("That action could not be completed.")
                            return
                    except Exception:
                        logger.exception(f"Exception during action execution for intent {intent_id}")
                        self.handle_failure("An error occurred while performing that action.")
                        self.reset_to_standby()
                        return

                    voice_file = intent_cfg.get('audio_file')
                    caption = intent_cfg.get('caption', "")

                    try:
                        overlay.trigger_success()
                    except Exception:
                        pass

                    overlay.set_mode('speaking')
                    overlay.set_caption(caption)

                    from config import get_audio_path
                    if voice_file:
                        audio_path = get_audio_path(voice_file)
                        if os.path.exists(audio_path):
                            try:
                                # WAIT FOR AUDIO_ENDED
                                event = overlay.register_audio_event(str(current_gen_id))
                                logger.info(f"[AUDIO_TRACE] wait begin id={str(current_gen_id)}")
                                play_start = time.time()
                                overlay.play_voice_line(audio_path, str(current_gen_id))
                                logger.info(f"[TIMING] Overlay playback trigger: {time.time() - play_start:.2f}s")
                                completed = self.wait_for_audio(event)
                                if not completed:
                                    logger.error("Audio event timeout for intent voice.")
                                    overlay.hide()
                                    overlay.clear_audio_event(str(current_gen_id))
                                    return
                                overlay.clear_audio_event(str(current_gen_id))
                                overlay.hide()
                            except Exception as e:
                                logger.error(f"Overlay playback failed: {e}, falling back to local play_audio")
                                play_audio(audio_path)
                                overlay.hide()
                        else:
                            logger.error(f"Audio file missing for intent {intent_id}: {audio_path}")
                            overlay.set_caption(f"Audio missing: {voice_file}")
                elif intent_id != "open_app":
                    logger.warning(f"Intent {intent_id} not found in registry.")
                    self.handle_failure(f"I don't know how to perform {intent_id}.")
                    self.reset_to_standby()
                    return

            elif result.get("type") == "answer":
                answer_text = result.get("text", "")
                overlay.record_conversation("Sage", answer_text)
                long_answer = len(answer_text) >= 280
                if result.get("show_answer_panel") or long_answer:
                    self.show_answer_panel(answer_text)
                spoken_text = (
                    "Bunseki, here's your answer. I've placed it in the panel to my left."
                    if long_answer else answer_text
                )
                overlay.set_mode('speaking')
                overlay.set_caption(spoken_text)

                # Defensive re-confirmation that we are still in thinking mode
                # during translation and synthesis stages.
                try:
                    overlay.set_mode('thinking')
                except Exception:
                    pass

                # IMPORTANT: Do NOT set_caption(answer_text) here to prevent English flash.
                # Only set caption AFTER translation and synthesis are ready.

                try:
                    from translate import to_great_sage_japanese
                    from tts import synthesize_great_sage_voice

                    # 1. Translation
                    trans_start = time.time()
                    japanese_text = to_great_sage_japanese(spoken_text)
                    trans_duration = time.time() - trans_start
                    logger.info(f"[TIMING] Translation: {trans_duration:.2f}s")

                    # 2. Synthesis
                    tts_start = time.time()
                    audio_path = synthesize_great_sage_voice(japanese_text)
                    tts_duration = time.time() - tts_start
                    logger.info(f"[TIMING] Fish Audio TTS request: {tts_duration:.2f}s")

                    audio_path = str(audio_path)

                    # 3. Playback: Caption first, then Voice
                    overlay.set_mode('speaking')
                    overlay.set_caption(spoken_text)

                    try:
                        overlay.trigger_success()
                    except Exception:
                        pass

                    # 4. WAIT FOR AUDIO_ENDED
                    audio_event = overlay.register_audio_event(str(current_gen_id))
                    play_start = time.time()
                    overlay.play_voice_line(audio_path, str(current_gen_id))
                    logger.info(f"[TIMING] Overlay playback trigger: {time.time() - play_start:.2f}s")

                    completed = self.wait_for_audio(audio_event, self.speech_timeout(japanese_text))

                    if not completed:
                        logger.error("Audio playback timeout or error reported by overlay.")
                        overlay.hide()
                        overlay.clear_audio_event(str(current_gen_id))
                        # Trigger failure feedback for the user
                        self.handle_failure("I couldn't finish speaking.")
                    else:
                        overlay.clear_audio_event(str(current_gen_id))
                        overlay.hide()

                except Exception as e:
                    logger.error(f"Dynamic voice pipeline failed: {e}")
                    # Avoid calling the same unavailable/invalid Fish Audio voice again
                    # just to synthesize an error message.
                    self.handle_failure("I couldn't synthesize a response.", speak=False)

        except Exception as e:
            logger.exception(f"Error in listen loop: {e}")
            self.handle_failure("An unexpected error occurred.")

        finally:
            total_duration = time.time() - start_total
            logger.info(f"[TIMING] Total pipeline: {total_duration:.2f}s")
            self.reset_to_standby(release=True)

    def reset_to_standby(self, release=False):
        time.sleep(0.2 if self.stop_requested.is_set() else 2)
        overlay.set_mode('standby')
        overlay.set_caption("")
        overlay.hide()
        if release:
            with self._listen_lock:
                self.is_listening = False

    def setup_hotkey(self):
        """Sets up the global hotkey trigger."""
        # Convert 'ctrl+alt+s' to pynput format: '<ctrl>+<alt>+s'
        # pynput's GlobalHotKeys expects keys as strings. Special keys are wrapped in <>.
        special_keys = {'ctrl', 'alt', 'shift', 'win', 'cmd'}

        parts = HOTKEY.split('+')
        formatted_parts = []
        for p in parts:
            p = p.strip().lower()
            if p in special_keys:
                formatted_parts.append(f"<{p}>")
            else:
                formatted_parts.append(p)

        hotkey_string = "+".join(formatted_parts)
        logger.info(f"Registering hotkey: {hotkey_string}")

        # Start the hotkey listener and block
        def run_listener():
            with keyboard.GlobalHotKeys({
                hotkey_string: self.trigger_listen
            }) as h:
                h.join()

        listener_thread = threading.Thread(target=run_listener, daemon=True)
        listener_thread.start()

    def quit_app(self):
        logger.info("Quitting Great Sage...")
        self.tray.stop()
        self.tray.stop()
        os._exit(0)

    def on_overlay_ready(self):
        """Called by pywebview once the GUI loop is live and the window is ready."""
        logger.info("Overlay ready — registering hotkey.")
        overlay.set_visual_settings(overlay.load_visual_settings())
        self.setup_hotkey()

    def run(self):
        """Launches all components. webview.start()MUST be on the main thread."""
        logger.info("[PROCESS_TRACE] before GreatSageApp.run()")
        logger.info("Starting Great Sage Assistant...")

        # 1. Start Tray in background
        self.tray.start()

        # 2. Create overlay window (does not start the event loop yet)
        overlay.start()

        # 3. Block on main thread; on_ready runs when webview can start evaluate_js
        overlay.run(on_ready=self.on_overlay_ready)
        logger.info("[SHUTDOWN_TRACE] overlay.run() returned")
        logger.info("[PROCESS_TRACE] after GreatSageApp.run()")

    def quit_app(self):
        logger.info("Quitting Great Sage...")
        self.tray.stop()
        # Since webview.start() is blocking the main thread,
        # we use os._exit to force the process to terminate.
        # Use os._exit(0) for a clean forced exit.
        os._exit(0)

if __name__ == "__main__":
    app = GreatSageApp()
    app.run()
