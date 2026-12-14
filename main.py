import threading
import time
import logging
import os
import sys
import atexit
import copy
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
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler()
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

    def toggle_pause(self):
        self.is_paused = not self.is_paused
        state = "Paused" if self.is_paused else "Active"
        logger.info(f"Assistant state changed to: {state}")
        overlay.set_caption(f"Assistant {state}")

    def listen_loop(self):
        """The core pipeline: STT -> Brain -> Action -> Feedback."""
        start_total = time.time()
        overlay.show() # Core should appear when we start listening
        overlay.set_mode('listening')
        overlay.set_caption("Listening...")

        # Generation ID to prevent stale AUDIO_ENDED events from hiding new interactions
        current_gen_id = time.time()

        try:
            # 1. STT
            stt_start = time.time()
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
                from screen_assist import is_screen_request, wants_fill, answer_from_screen
                overlay.set_mode('thinking')
                overlay.set_caption("Thinking...")
                if is_screen_request(text):
                    # Hide the translucent core while capturing so it cannot obscure page content.
                    overlay.hide()
                    time.sleep(0.3)
                    try:
                        screen_answer = answer_from_screen(text, fill=wants_fill(text))
                        result = {"type": "answer", "text": screen_answer}
                    except Exception as exc:
                        logger.exception("On-screen study assistance failed")
                        from screen_assist import ScreenAssistError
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

                            overlay.set_caption(japanese_text)
                            overlay.play_voice_line(str(audio_path))

                            # WAIT FOR AUDIO_ENDED
                            event = overlay.register_audio_event(str(current_gen_id))
                            logger.info(f"[AUDIO_TRACE] wait begin id={str(current_gen_id)}")
                            overlay.play_voice_line(str(audio_path), str(current_gen_id))
                            completed = self.wait_for_audio(event)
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
                                play_start = time.time()
                                overlay.play_voice_line(audio_path)
                                logger.info(f"[TIMING] Overlay playback trigger: {time.time() - play_start:.2f}s")

                                # WAIT FOR AUDIO_ENDED
                                event = overlay.register_audio_event(str(current_gen_id))
                                logger.info(f"[AUDIO_TRACE] wait begin id={str(current_gen_id)}")
                                overlay.play_voice_line(audio_path, str(current_gen_id))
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
                overlay.set_mode('speaking')
                overlay.set_caption(answer_text)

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
                    japanese_text = to_great_sage_japanese(answer_text)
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
                    overlay.set_caption(answer_text)

                    play_start = time.time()
                    overlay.play_voice_line(audio_path)
                    logger.info(f"[TIMING] Overlay playback trigger: {time.time() - play_start:.2f}s")

                    try:
                        overlay.trigger_success()
                    except Exception:
                        pass

                    # 4. WAIT FOR AUDIO_ENDED
                    audio_event = overlay.register_audio_event(str(current_gen_id))
                    overlay.play_voice_line(audio_path, str(current_gen_id))

                    completed = self.wait_for_audio(audio_event)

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
