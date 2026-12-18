"""Small provider adapter for local Ollama and Inferway's OpenAI-compatible API."""
import json

import requests

from config import (
    AI_PROVIDER,
    INFERWAY_API_KEY,
    INFERWAY_BASE_URL,
    OLLAMA_HOST,
)


def _inferway_payload(payload: dict) -> dict:
    """Convert the Ollama-shaped internal request into Chat Completions format."""
    image_mime_type = payload.get("_image_mime_type", "image/jpeg")
    messages = []
    for message in payload.get("messages", []):
        converted = {"role": message.get("role", "user")}
        if message.get("images"):
            content = [{"type": "text", "text": str(message.get("content", ""))}]
            for image in message["images"]:
                content.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:{image_mime_type};base64,{image}"},
                })
            converted["content"] = content
        else:
            converted["content"] = message.get("content", "")
        messages.append(converted)

    body = {
        "model": payload["model"],
        "messages": messages,
        "stream": False,
    }
    options = payload.get("options", {})
    for key in ("temperature", "top_p", "stop"):
        if key in options:
            body[key] = options[key]
    body["max_tokens"] = options.get("num_predict", payload.get("max_tokens", 1024))

    if payload.get("format") == "json":
        body["response_format"] = {"type": "json_object"}
    elif isinstance(payload.get("format"), dict):
        body["response_format"] = payload["format"]

    # Inferway's Qwen models can disable hidden reasoning to keep assistant turns quick.
    if payload.get("reasoning_effort"):
        body["reasoning_effort"] = payload["reasoning_effort"]
    elif payload.get("think") is not True:
        body["reasoning_effort"] = "none"
    return body


def post_chat(payload: dict, *, timeout: float):
    """Post a chat request and normalize its successful response to Ollama's shape."""
    if AI_PROVIDER == "ollama":
        local_payload = dict(payload)
        local_payload.pop("_image_mime_type", None)
        return requests.post(f"{OLLAMA_HOST.rstrip('/')}/api/chat", json=local_payload, timeout=timeout)

    if not INFERWAY_API_KEY:
        raise RuntimeError("Inferway is selected, but INFERWAY_API_KEY is not configured.")

    response = requests.post(
        f"{INFERWAY_BASE_URL}/chat/completions",
        json=_inferway_payload(payload),
        headers={"Authorization": f"Bearer {INFERWAY_API_KEY}", "Content-Type": "application/json"},
        timeout=timeout,
    )
    try:
        data = response.json()
    except ValueError:
        if response.ok:
            response.status_code = 502
            response._content = json.dumps({"error": "Inferway returned an invalid JSON response."}).encode()
        return response

    # Inferway can report a late failure inside an HTTP 200 response body.
    if isinstance(data, dict) and data.get("error"):
        if response.ok:
            response.status_code = 502
            response._content = json.dumps(data).encode("utf-8")
        return response

    if not response.ok:
        return response

    choices = data.get("choices", []) if isinstance(data, dict) else []
    message = choices[0].get("message", {}) if choices and isinstance(choices[0], dict) else {}
    content = message.get("content", "") if isinstance(message, dict) else ""
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    response._content = json.dumps({"message": {"content": content}, "usage": data.get("usage", {})}).encode("utf-8")
    return response
