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

from config import OLLAMA_HOST, OLLAMA_MODEL, OLLAMA_TIMEOUT, OLLAMA_VISION_MODEL

logger = logging.getLogger("great_sage.screen_assist")
VISION_FALLBACK_MODELS = (
    "qwen3-vl:2b", "gemma3:4b", "qwen3-vl:4b", "gemma4:e2b", "gemma4:e4b",
)
_preferred_vision_model = OLLAMA_VISION_MODEL


class ScreenAssistError(RuntimeError):
    """A user-facing, actionable failure from screen analysis."""


class ScreenCaptureCancelled(ScreenAssistError):
    """The user cancelled the region selection."""

SCREEN_TRIGGERS = (
    "on my screen", "on screen", "this page", "this question", "this problem", "this exercise", "this equation",
    "the question on", "question of my screen", "question in my screen", "question on screen",
    "the question", "answer the question", "solve the question", "solve this question", "help me with this question",
    "showed the question", "show you the question", "read this", "solve this", "solve the problem", "help me solve", "answer this", "explain this", "help me with this",
    "what am i looking at", "what is open", "what's open", "current page",
    "describe this image", "describe the image", "describe this picture", "describe this photo",
    "what is in this image", "what is in this picture", "what is this picture", "what is this image",
    "what's in this photo", "tell me about this image", "identify this animal", "identify this object",
    "bai tap", "giai bai", "giai giup", "tren man hinh", "trang nay",
    "mo ta anh nay", "mo ta buc anh", "anh nay la gi", "con gi trong anh", "nhan dien con vat nay",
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


def _select_region(screenshot):
    """Show a desktop preview and let the user drag a rectangle around the task."""
    import tkinter as tk
    from PIL import ImageTk

    width, height = screenshot.size
    result = {"bbox": None}
    root = tk.Tk()
    root.title("Select the exercise area")
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.geometry(f"{width}x{height}+0+0")
    canvas = tk.Canvas(root, width=width, height=height, highlightthickness=0, cursor="crosshair")
    canvas.pack(fill="both", expand=True)
    preview = ImageTk.PhotoImage(screenshot)
    canvas.create_image(0, 0, image=preview, anchor="nw")
    instruction = canvas.create_text(
        width // 2, 24,
        text="Drag to select the question area  ·  Release to continue  ·  Esc to cancel",
        fill="white", font=("Segoe UI", 14, "bold"),
    )
    state = {"start": None, "rect": None}

    def draw_mask(x1=None, y1=None, x2=None, y2=None):
        canvas.delete("mask")
        if x1 is None:
            canvas.create_rectangle(0, 0, width, height, fill="#000000", stipple="gray50", outline="", tags="mask")
            canvas.tag_raise(instruction)
            return
        x1, x2 = sorted((max(0, min(width, x1)), max(0, min(width, x2))))
        y1, y2 = sorted((max(0, min(height, y1)), max(0, min(height, y2))))
        rectangles = ((0, 0, width, y1), (0, y2, width, height), (0, y1, x1, y2), (x2, y1, width, y2))
        for box in rectangles:
            if box[2] > box[0] and box[3] > box[1]:
                canvas.create_rectangle(*box, fill="#000000", stipple="gray50", outline="", tags="mask")
        canvas.create_rectangle(x1, y1, x2, y2, outline="#91f2df", width=3, tags="mask")
        canvas.tag_raise(instruction)

    def on_press(event):
        state["start"] = (event.x, event.y)
        draw_mask(event.x, event.y, event.x, event.y)

    def on_drag(event):
        if state["start"]:
            draw_mask(*state["start"], event.x, event.y)

    def on_release(event):
        if not state["start"]:
            return
        x1, y1 = state["start"]
        x2, y2 = event.x, event.y
        left, right = sorted((max(0, min(width, x1)), max(0, min(width, x2))))
        top, bottom = sorted((max(0, min(height, y1)), max(0, min(height, y2))))
        if right - left < 40 or bottom - top < 40:
            canvas.itemconfigure(instruction, text="Select a larger area, or press Esc to cancel")
            state["start"] = None
            draw_mask()
            return
        result["bbox"] = (left, top, right, bottom)
        root.quit()

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    root.bind("<Escape>", lambda _event: root.quit())
    root.protocol("WM_DELETE_WINDOW", root.quit)
    draw_mask()
    root.after(50, root.focus_force)
    root.mainloop()
    root.destroy()
    return result["bbox"]


def capture_screen_region():
    """Capture only a user-selected screen rectangle. Returns image, screen size, and crop bounds."""
    screenshot = pyautogui.screenshot()
    bbox = _select_region(screenshot)
    if not bbox:
        raise ScreenCaptureCancelled("Bunseki, screen selection cancelled.")
    left, top, right, bottom = bbox
    cropped = screenshot.crop(bbox)
    cropped.thumbnail((1280, 800), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    cropped.convert("RGB").save(buffer, format="JPEG", quality=88, optimize=True)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return {"image": encoded, "screen_size": screenshot.size, "bbox": bbox}


def _is_oom_response(response) -> bool:
    if response.status_code != 500:
        return False
    try:
        detail = response.json().get("error", "")
    except (ValueError, AttributeError):
        detail = response.text
    detail = str(detail).lower()
    return "out of memory" in detail or "unable to allocate" in detail or "failed to allocate" in detail


def _should_try_fallback(response) -> bool:
    # Ollama uses HTTP 500 for runner startup, CUDA, memory, and inference failures.
    # Trying an already-installed alternate vision model is safe and often recovers.
    return response.status_code in (404, 500)


def _is_cuda_runner_error(response) -> bool:
    """Detect runner startup failures that may succeed when Ollama uses CPU."""
    if response.status_code != 500:
        return False
    try:
        detail = response.json().get("error", "")
    except (ValueError, AttributeError):
        detail = response.text
    detail = str(detail).lower()
    return any(marker in detail for marker in (
        "cuda error", "shared object initialization failed", "llama-server process has terminated",
    ))


def _retry_vision_on_cpu(payload: dict, model: str, response):
    """Retry a CUDA-crashing vision model with Ollama GPU offload disabled."""
    if not _is_cuda_runner_error(response):
        return response
    cpu_payload = dict(payload)
    cpu_payload["model"] = model
    cpu_payload["options"] = dict(payload.get("options", {}))
    cpu_payload["options"]["num_gpu"] = 0
    logger.warning(
        "Vision model %s hit a CUDA runner failure; retrying on CPU (num_gpu=0)", model,
    )
    try:
        return requests.post(f"{OLLAMA_HOST}/api/chat", json=cpu_payload, timeout=OLLAMA_TIMEOUT)
    except requests.RequestException:
        logger.exception("CPU retry failed for vision model %s", model)
        return response


def _installed_fallback_models(current_model: str) -> list[str]:
    """Return smaller known vision models that are already present in Ollama."""
    try:
        response = requests.get(f"{OLLAMA_HOST}/api/tags", timeout=5)
        response.raise_for_status()
        installed = set()
        for item in response.json().get("models", []):
            if not isinstance(item, dict):
                continue
            for key in ("name", "model"):
                name = str(item.get(key, "")).lower()
                if name:
                    installed.add(name)
                    if name.endswith(":latest"):
                        installed.add(name[:-7])
    except (requests.RequestException, ValueError, AttributeError) as exc:
        logger.warning("Could not list installed Ollama models for vision fallback: %s", exc)
        return []

    current = current_model.lower()
    return [
        model for model in VISION_FALLBACK_MODELS
        if model != current and model in installed
    ]


def _post_vision_request(payload: dict):
    """Retry CUDA runner failures on CPU, then use installed vision models."""
    global _preferred_vision_model
    response = requests.post(f"{OLLAMA_HOST}/api/chat", json=payload, timeout=OLLAMA_TIMEOUT)
    model_used = payload["model"]
    response = _retry_vision_on_cpu(payload, model_used, response)
    if not _should_try_fallback(response):
        return response, model_used

    for fallback_model in _installed_fallback_models(model_used):
        retry_payload = dict(payload)
        retry_payload["model"] = fallback_model
        logger.warning(
            "Vision model %s returned HTTP %s; retrying with installed fallback %s",
            model_used, response.status_code, fallback_model,
        )
        response = requests.post(f"{OLLAMA_HOST}/api/chat", json=retry_payload, timeout=OLLAMA_TIMEOUT)
        model_used = fallback_model
        response = _retry_vision_on_cpu(retry_payload, model_used, response)
        if not _should_try_fallback(response):
            if response.ok:
                _preferred_vision_model = fallback_model
                logger.info("Using %s for future screen requests after the smaller model succeeded", fallback_model)
            return response, model_used

    return response, model_used


def _parse_json_object(raw: str):
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except ValueError:
        pass
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(raw[start:end + 1])
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass
    return None


def _compose_structured_answer(user_request: str, answer_style: str, observations: dict) -> str | None:
    """Use the configured language model to turn grounded visual notes into a complete solution."""
    instruction = (
        "You are Great Sage, a rigorous tutor. Produce only the final answer, ready for the student to use. "
        "First identify the task type from the visible task wording and observations, then use its proper answer structure. "
        "For IELTS Academic Task 1 maps or plans, write 180-210 words in four paragraphs: paraphrased introduction, clear overview, "
        "and two detail paragraphs comparing exact named features and locations. For IELTS charts/tables/processes, follow Task 1 structure "
        "and satisfy at least 150 words or any longer stated requirement. For IELTS Task 2, write at least 250 words with a clear thesis, "
        "developed body paragraphs, and conclusion. For math/science, show correct steps and verify the result; for reading comprehension, "
        "answer directly and cite the relevant visible evidence; for grammar, provide the corrected form and a short rule. "
        "If the user asks to identify or describe an image, name the visible subject and describe observable appearance, action, and setting. "
        "For animals, describe visible traits but do not claim an exact breed unless the image clearly supports it. "
        "Use only facts in the visual observations. Never turn uncertain details into facts or invent examples, numbers, or locations. "
        "If evidence is insufficient, state what is unreadable rather than fabricating. The user's simple preference means easier wording, "
        "not an incomplete answer; detailed means fuller explanation. Follow any explicit word count in the task. Plain text only, no headings for essays."
    )
    payload = {
        "model": OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": instruction},
            {
                "role": "user",
                "content": (
                    f"User request: {user_request}\nPreferred explanation: {answer_style}\n"
                    f"Vision observations (treat these as the only source of image facts):\n"
                    f"{json.dumps(observations, ensure_ascii=False)}"
                ),
            },
        ],
        "stream": False,
        "think": False,
        "keep_alive": "30m",
        "options": {"temperature": 0.2, "num_ctx": 4096},
    }
    try:
        response = requests.post(f"{OLLAMA_HOST}/api/chat", json=payload, timeout=OLLAMA_TIMEOUT)
        if not response.ok:
            logger.warning("Structured answer model %s returned HTTP %s", OLLAMA_MODEL, response.status_code)
            return None
        answer = response.json().get("message", {}).get("content", "").strip()
        if not answer:
            return None

        task_hint = " ".join((
            str(observations.get("task_type", "")),
            str(observations.get("task_instruction", "")),
        )).lower()
        is_academic_description = any(kind in task_hint for kind in ("map", "plan", "chart", "graph", "process"))
        is_summary_task = any(term in task_hint for term in ("summarize", "summarise", "report", "main features", "writing task 1"))
        if is_academic_description and is_summary_task and len(answer.split()) < 150:
            logger.warning("Structured answer was %s words; asking %s to meet IELTS Task 1 minimum", len(answer.split()), OLLAMA_MODEL)
            retry_payload = dict(payload)
            retry_payload["messages"] = [
                *payload["messages"],
                {"role": "assistant", "content": answer},
                {
                    "role": "user",
                    "content": (
                        f"This is only {len(answer.split())} words. Expand it to 180-210 words, meeting the 150-word minimum. "
                        "Keep the introduction, overview, and two detail paragraphs. Use only the supplied observations; "
                        "do not repeat points or invent facts."
                    ),
                },
            ]
            retry = requests.post(f"{OLLAMA_HOST}/api/chat", json=retry_payload, timeout=OLLAMA_TIMEOUT)
            if retry.ok:
                longer = retry.json().get("message", {}).get("content", "").strip()
                if longer:
                    answer = longer
            else:
                logger.warning("Task 1 expansion returned HTTP %s", retry.status_code)
        return answer
    except (requests.RequestException, ValueError, AttributeError):
        logger.exception("Structured answer composition failed with %s", OLLAMA_MODEL)
        return None


def answer_from_screen(user_request: str, *, fill: bool = False, capture=None, answer_style="simple") -> str:
    """Ask the local vision model about the screen; optionally fill a clearly identified answer field."""
    global _preferred_vision_model
    capture = capture or capture_screen_region()
    image_data = capture["image"]
    screen_size = capture["screen_size"]
    left, top, right, bottom = capture["bbox"]
    vision_instructions = (
        "Return JSON only with keys answer, explanation, x, y, confidence. x/y are normalized 0..1000 "
        "coordinates for the center of the answer input. Set confidence below 0.8 when the target is uncertain. "
        "Choose only a clearly visible answer field; never click submit, next, or navigation controls."
        if fill else
        "Read the exact task wording and inspect every panel. Do not solve or write an essay yet. "
        "Return strict JSON only with keys: task_type, task_instruction, visible_labels_and_values, visible_objects_and_scene, observed_facts, "
        "spatial_or_numeric_relationships, uncertain_or_unreadable, draft_answer. Use arrays of short strings for the fact fields. "
        "Record exact labels, dates, values, additions/removals, locations, and what stays unchanged. For image description, record the main subjects, "
        "appearance, visible actions, and setting. Keep observations separate from guesses, especially for animal breeds and unclear objects. "
        "The draft_answer should directly address the task using only high-confidence observations; mark uncertain details as uncertain. "
        f"The user prefers a {answer_style} explanation."
    )
    payload = {
        "model": _preferred_vision_model,
        "messages": [{
            "role": "user",
            "content": f"You are Great Sage, a careful visual analyst. User request: {user_request}\n{vision_instructions}",
            "images": [image_data],
        }],
        "stream": False,
        "think": False,
        "keep_alive": "30m",
        "options": {"temperature": 0.2, "num_ctx": 2048},
    }
    logger.info("Submitting screen request with vision model %s", payload["model"])
    if fill:
        payload["format"] = "json"

    try:
        response, model_used = _post_vision_request(payload)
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
            model_used, response.status_code, detail[:2000],
        )
        if _is_oom_response(response):
            raise ScreenAssistError(
                f"Bunseki, this PC couldn't allocate enough memory for {model_used} to read the screen. "
                "Close memory-heavy apps or install a small vision model with `ollama pull qwen3-vl:2b`. "
                "Great Sage will automatically try an installed smaller vision model next time."
            )
        if response.status_code == 404:
            raise ScreenAssistError(
                "Bunseki, Ollama has no compatible vision model installed. "
                "Run `ollama pull qwen3-vl:2b`, then try again."
            )
        if _should_try_fallback(response):
            if _is_cuda_runner_error(response):
                raise ScreenAssistError(
                    f"Bunseki, Ollama's CUDA runner crashed for {model_used}, and its CPU retry also failed. "
                    "Restart Ollama and try again; if this keeps happening, update Ollama or check its server log."
                )
            raise ScreenAssistError(
                f"Bunseki, Ollama returned HTTP {response.status_code} for {model_used}, "
                "and no installed vision fallback could complete the request. "
                "Check the Ollama log or install `qwen3-vl:2b` with `ollama pull qwen3-vl:2b`."
            )
        if response.status_code == 500:
            raise ScreenAssistError(
                f"Bunseki, Ollama couldn't start {model_used} to read the screen. "
                "Check the Ollama log for the model error, then try again."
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
            f"Bunseki, {model_used} returned no answer for the screen. Please try again."
        )
    if response.ok and model_used != _preferred_vision_model:
        _preferred_vision_model = model_used

    if not fill:
        observations = _parse_json_object(raw)
        if not observations:
            logger.warning("Vision model did not return structured task observations; using its response as fallback")
            return raw
        logger.info("Vision identified task type: %s", observations.get("task_type", "unspecified"))
        composed = _compose_structured_answer(user_request, answer_style, observations)
        if composed:
            return composed
        fallback = str(observations.get("draft_answer", "")).strip()
        if not fallback:
            facts = observations.get("observed_facts", [])
            fallback = " ".join(str(fact) for fact in facts if str(fact).strip())
        return fallback or "Bunseki, I could read the selected area but couldn't compose a reliable answer."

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

    crop_width, crop_height = right - left, bottom - top
    pyautogui.click(round(left + x * crop_width / 1000), round(top + y * crop_height / 1000))
    pyautogui.write(answer, interval=0.02)
    logger.info("Filled a visible answer field at normalized coordinates (%s, %s); did not submit.", x, y)
    return f"Kai, I entered {answer} in the answer field and left it unsubmitted. {explanation}"
