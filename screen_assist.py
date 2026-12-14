"""On-demand visual assistance for the currently visible desktop screen."""
import base64
import io
import json
import logging
import re
import unicodedata

import pyautogui
import requests
from PIL import Image

from config import OLLAMA_HOST, OLLAMA_TIMEOUT, OLLAMA_VISION_MODEL

logger = logging.getLogger("great_sage.screen_assist")


class ScreenAssistError(RuntimeError):
    """A user-facing, actionable failure from screen analysis."""

SCREEN_TRIGGERS = (
    "on my screen", "on screen", "this page", "this question", "this problem", "this exercise", "this equation",
    "the question on", "read this", "solve this", "solve the problem", "help me solve", "answer this", "explain this", "help me with this",
    "what am i looking at", "what is open", "what's open", "current page",
    "bai tap", "giai bai", "giai giup", "tren man hinh", "trang nay",
    "fill in", "fill this", "enter the answer", "type the answer", "type answer",
    "dien dap an", "dien vao", "nhap dap an",
)
FILL_TRIGGERS = (
    "fill in", "fill this", "fill the answer", "enter the answer", "type the answer", "put the answer",
    "write the answer", "dien dap an", "dien vao", "nhap dap an",
)


def is_screen_request(text: str) -> bool:
    normalized = _normalize(text)
    return any(trigger in normalized for trigger in SCREEN_TRIGGERS)


def wants_fill(text: str) -> bool:
    normalized = _normalize(text)
    return any(trigger in normalized for trigger in FILL_TRIGGERS)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower().replace("đ", "d"))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", text).split())


def _capture_screen():
    screenshot = pyautogui.screenshot()
    original_size = screenshot.size
    screenshot.thumbnail((1600, 1000), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    screenshot.convert("RGB").save(buffer, format="JPEG", quality=84, optimize=True)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return encoded, original_size


def answer_from_screen(user_request: str, *, fill: bool = False) -> str:
    """Ask the local vision model about the screen; optionally fill a clearly identified answer field."""
    image_data, screen_size = _capture_screen()
    fill_rules = (
        "Return JSON only with keys answer, explanation, x, y, confidence. x/y are normalized 0..1000 "
        "coordinates for the center of the answer input. Set confidence below 0.8 when the target is uncertain. "
        "Choose only a clearly visible answer field; never click submit, next, or navigation controls."
        if fill else
        "Explain the visible exercise in a natural, concise way. Give the answer and a few short reasoning steps. "
        "If text is too small or ambiguous, say exactly what is unclear instead of guessing. Do not claim to have interacted with the page."
    )
    payload = {
        "model": OLLAMA_VISION_MODEL,
        "messages": [{
            "role": "user",
            "content": f"You are Great Sage, a calm study assistant. User request: {user_request}\n{fill_rules}",
            "images": [image_data],
        }],
        "stream": False,
        "think": False,
        "keep_alive": "30m",
        "options": {"temperature": 0.2},
    }
    if fill:
        payload["format"] = "json"

    try:
        response = requests.post(f"{OLLAMA_HOST}/api/chat", json=payload, timeout=OLLAMA_TIMEOUT)
    except requests.RequestException as exc:
        logger.exception("Could not reach Ollama vision endpoint %s/api/chat", OLLAMA_HOST)
        raise ScreenAssistError(
            "Bunseki, I can't reach Ollama. Please make sure Ollama is running, then try again."
        ) from exc

    if not response.ok:
        # Ollama usually includes the useful runner/model failure in its response body,
        # while HTTPError itself only reports the status and URL.
        detail = response.text.strip()
        logger.error(
            "Ollama vision request failed: model=%s status=%s body=%s",
            OLLAMA_VISION_MODEL, response.status_code, detail[:2000],
        )
        if response.status_code == 500:
            raise ScreenAssistError(
                f"Bunseki, Ollama's vision engine failed while reading the screen with "
                f"{OLLAMA_VISION_MODEL}. Update Ollama to the latest version, restart it, "
                "and try again. If it continues, check the Ollama log for the model error."
            )
        if response.status_code == 404:
            raise ScreenAssistError(
                f"Bunseki, Ollama couldn't find the vision model {OLLAMA_VISION_MODEL}. "
                f"Pull that model in Ollama, or set OLLAMA_VISION_MODEL to an installed vision model."
            )
        raise ScreenAssistError(
            f"Bunseki, Ollama returned HTTP {response.status_code} while reading the screen. "
            "Check that Ollama is running and the vision model is available."
        )

    try:
        raw = response.json().get("message", {}).get("content", "").strip()
    except (ValueError, AttributeError) as exc:
        logger.exception("Ollama returned an invalid screen-analysis response")
        raise ScreenAssistError("Bunseki, Ollama returned an unreadable response. Please try again.") from exc
    if not raw:
        raise ScreenAssistError(
            f"Bunseki, {OLLAMA_VISION_MODEL} returned no answer for the screen. Please try again."
        )

    if not fill:
        return raw

    result = json.loads(raw)
    answer = str(result.get("answer", "")).strip()
    explanation = str(result.get("explanation", "")).strip()
    x = y = 0.0
    try:
        x = float(result["x"])
        y = float(result["y"])
        confidence = float(result.get("confidence", 0))
    except (KeyError, TypeError, ValueError):
        confidence = 0

    if not answer:
        return "Bunseki, I couldn't identify a reliable answer from the visible page."
    if confidence < 0.8 or not (0 <= x <= 1000 and 0 <= y <= 1000):
        return f"Kai, the answer appears to be {answer}. I couldn't safely identify the answer field, so I left the page unchanged. {explanation}"

    width, height = screen_size
    pyautogui.click(round(x * width / 1000), round(y * height / 1000))
    pyautogui.write(answer, interval=0.02)
    logger.info("Filled a visible answer field at normalized coordinates (%s, %s); did not submit.", x, y)
    return f"Kai, I entered {answer} in the answer field and left it unsubmitted. {explanation}"
