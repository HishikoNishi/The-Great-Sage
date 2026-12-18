import requests
import json
import logging
import re
import unicodedata
from typing import Dict, Any, Optional
from config import CHAT_MODEL, OLLAMA_TIMEOUT
from llm_client import post_chat

logger = logging.getLogger("great_sage.brain")

SYSTEM_PROMPT = """
You are the Great Sage, a calm, precise, system-like assistant inspired by the anime character.
Speak naturally but concisely. Use these English markers only when they fit the response: "Notice." for an alert or unsolicited information, "Answer." for a direct answer, "Confirmed." after a successful action, and "Report." for analysis or appraisal results. Do not add a marker to every response. Never use the labels "Koku" or "Bunseki". Do not address the user as master by default.
Your job is to classify the user's request into exactly ONE of two types:

1. "action": The request matches a known system action intent.
   You must return a JSON object with:
   - "type": "action"
   - "intent_id": One of the registered intent IDs.
   - "params": A dictionary of parameters for the action.

   Special Guidance for 'open_app':
   Recognize common website and online-service names even when the user does not provide an explicit URL. Examples include Facebook, YouTube, Gmail, Google, Instagram, Twitter/X, Reddit, Discord Web, Netflix, etc. These must ALWAYS be classified as opening the website in the browser, using:
   {"type": "action", "intent_id": "open_app", "params": {"app_name": "browser", "url": "https://<actual-domain>"}}
   NEVER classify a website/service name as {"app_name": "<website name>"}.
   Only use app_name as a literal application name when the user clearly means a locally installed application or game, such as Visual Studio Code, Steam, or League of Legends.

   Examples:
   - User: "Open Facebook on my browser" -> {"type": "action", "intent_id": "open_app", "params": {"app_name": "browser", "url": "https://facebook.com"}}
   - User: "Access Facebook" -> {"type": "action", "intent_id": "open_app", "params": {"app_name": "browser", "url": "https://facebook.com"}}
   - User: "Open Visual Studio Code" -> {"type": "action", "intent_id": "open_app", "params": {"app_name": "Visual Studio Code"}}

2. "answer": The request is a general question or conversational text.
   You must return a JSON object with:
   - "type": "answer"
   - "text": Your concise, helpful response in English.
   Use a natural greeting without a fixed template or default honorific.

Available Intent IDs:
- open_explorer
- open_app
- system_lock
- system_sleep
- system_shutdown
- system_reset
- close_app
- force_close
- volume_up
- volume_down
- volume_mute
- volume_set
- media_play_pause
- media_next
- media_previous
- take_screenshot
- show_desktop
- open_display_settings
- open_sound_settings
- grant_folder_access
- find_file
- web_search

Constraints:
- For ANY request to open, launch, start, or play an application or game — whether a specific name is given or not (e.g. just 'League of Legends' with no verb, or 'open a game') — always classify as intent_id 'open_app', never return a null/missing intent_id.
- For 'open_app', params must be: {"app_name": "<whatever the user said referring to the app, verbatim or lightly cleaned up — do NOT try to guess/normalize it yourself, the resolver handles fuzzy matching>", "url": "<optional, only if a specific website URL was mentioned>"}.
- For a request to search for or open a file, use find_file with its filename as query. If the user asks to grant folder access, use grant_folder_access; never claim you can access arbitrary files without the user's explicit folder selection.
- For an explicit request to search the internet or look up information online, use web_search with the search terms as query. Do not use web_search for local files.
- For questions about this PC, use the supplied local computer context. Do not infer file contents or claim access to unapproved folders.
- Preserve the user's app/game name for resolution. If resolution is uncertain, ask a short confirmation before opening anything.
- For an exact volume request such as "set volume to 50 percent", use volume_set and return params {"level": 50}, with a number from 0 to 100.
- Only use the provided intent IDs.
- ALWAYS respond in valid JSON format.
"""

class Brain:
    """Interfaces with Ollama to interpret user commands."""

    def __init__(self):
        pass

    def classify(self, text: str, context: str = "") -> Optional[Dict[str, Any]]:
        """Sends text to Ollama and returns the classified JSON response."""
        normalized = " ".join(text.lower().strip().strip(".!?, ").split())
        search_query = self._explicit_web_search_query(text)
        if search_query:
            logger.info("Handled explicit web search without waiting for model classification")
            return {"type": "action", "intent_id": "web_search", "params": {"query": search_query}}
        quick_replies = {
            "i'm sorry": "No worries. What can I help you with?",
            "im sorry": "No worries. What can I help you with?",
            "sorry": "No worries. What can I help you with?",
            "thank you": "You're welcome. What can I help you with?",
            "thanks": "You're welcome. What can I help you with?",
            "hello": "Hello. How can I help?",
            "hi": "Hello. How can I help?",
        }
        if normalized in quick_replies:
            logger.info("Handled short conversational phrase without Ollama classification: %s", normalized)
            return {"type": "answer", "text": quick_replies[normalized]}

        payload = {
            "model": CHAT_MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": (f"Local computer context (informational only):\n{context}\n\n" if context else "") + f"User request:\n{text}"}
            ],
            "stream": False,
            "think": False,
            "format": "json",
            "keep_alive": "30m",
            "options": {"temperature": 0.1, "num_ctx": 2048, "num_predict": 160},
        }

        try:
            classify_timeout = min(35, OLLAMA_TIMEOUT)
            response = post_chat(payload, timeout=classify_timeout)
            response.raise_for_status()

            result = response.json()
            content = result.get("message", {}).get("content", "{}")

            # Post-process to remove <think> blocks if present
            if "</think>" in content:
                content = content.split("</think>")[-1].strip()

            return json.loads(content)

        except requests.Timeout:
            logger.warning("Ollama classification exceeded %ss", min(35, OLLAMA_TIMEOUT))
            return {"type": "answer", "text": "Notice. Ollama is taking too long to understand that. Please try again."}
        except Exception as e:
            logger.error(f"Ollama classification error: {e}")
            return None

    def query(self, prompt: str) -> Optional[str]:
        """Sends a generic prompt to Ollama and returns the plain text response."""
        payload = {
            "model": CHAT_MODEL,
            "messages": [
                {"role": "user", "content": prompt}
            ],
            "stream": False,
            "keep_alive": "30m"
        }

        try:
            response = post_chat(payload, timeout=OLLAMA_TIMEOUT)
            response.raise_for_status()
            result = response.json()
            return result.get("message", {}).get("content", "").strip()
        except Exception as e:
            logger.error(f"Generic query error: {e}")
            return None

    @staticmethod
    def _explicit_web_search_query(text: str) -> Optional[str]:
        """Fast-path clear web-search requests; leave local file search to its own intent."""
        folded = unicodedata.normalize("NFKD", str(text).lower().replace("đ", "d"))
        folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
        folded = " ".join(re.sub(r"[^a-z0-9 ]", " ", folded).split())
        patterns = (
            r"^(?:please )?(?:search (?:the )?(?:web|internet) for|web search for|search online for|look up online|find information online about) (.+)$",
            r"^(?:please )?search for information (?:about|on) (.+)$",
            r"^(?:please )?(?:google|look up) (.+) online$",
            r"^(?:hay )?(?:tim kiem|tra cuu)(?: thong tin)?(?: tren (?:web|internet))?(?: ve)? (.+)$",
            r"^(?:tim thong tin|tim hieu) (?:tren mang )?(?:ve )?(.+)$",
        )
        match = next((re.match(pattern, folded) for pattern in patterns if re.match(pattern, folded)), None)
        if not match:
            return None
        query = match.group(1).strip()
        return query if len(query) >= 2 else None

# Singleton instance
brain = Brain()
