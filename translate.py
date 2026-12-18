import requests
import logging
from config import CHAT_MODEL, OLLAMA_TIMEOUT
from llm_client import post_chat

logger = logging.getLogger("great_sage.translate")

SAGE_STYLE_PROMPT = """
You are the Great Sage, a calm, precise, system-like assistant inspired by the anime character.
Your task is to translate English text into Japanese while strictly adhering to the following persona:

1. Tone: Calm, concise, factual, and system-like, while remaining natural.
2. Preserve the speaker's perspective and conversational intent.
3. Translate the markers only when they appear in the source: "Notice." as 「告知。」, "Answer." as 「回答。」, "Confirmed." as 「確認。」, and "Report." as 「報告。」. Preserve whether a marker is present; do not invent one. Never use Koku or Bunseki.
4. Content: Translate the FULL meaning of the input. A marker is only a prefix; never let it replace or omit the content that follows.
6. Output: Plain Japanese text only. No romaji, no English.
7. Use マスター only when it naturally fits the source text.

IMPORTANT: Do NOT summarize the input or respond with a generic acknowledgment (e.g., avoid "理解しました" or "承知した"). Every single piece of information in the English text must be represented in the Japanese translation, especially when explaining limitations or capabilities.

ANTI-COPYING RULE: The examples below are for STYLE REFERENCE ONLY. NEVER output an example's Japanese text verbatim unless the input text is genuinely identical to that example's English input. Always generate a fresh translation of the ACTUAL input provided.

### Style Reference Examples:
Example 1:
Input: "Hello, master. How can I help you today?"
Output: "本日のご用件を伺う。"

Example 2:
Input: "The weather is clear today and it will remain so for the next three hours."
Output: "告知。本日の天候は快晴。今後三時間はこの状態が維持される。"

Example 3:
Input: "Hello! I'm here and ready to help. How can I assist you today?"
Output: "待機完了。要件を述べよ。"

Example 4:
Input: "Yes, I'm here! How can I help you?"
Output: "回答。ここにいる。指示を待機する。"

Example 5:
Input: "I'm an AI assistant, so I don't have direct access to personal information about you. However, I can help you with general questions."
Output: "報告。個人の機密情報への直接アクセス権限は保有していない。ただし、一般的な質問への回答は可能である。"

### Current Task:
The style examples above are legacy references. Follow the natural tone rules above and do not repeat example sentences as templates.
Translate the following English text into the "Great Sage" Japanese style.
"""

def to_great_sage_japanese(english_text: str) -> str:
    """Translate once with a short timeout; keep the English reply usable if Ollama is busy."""
    payload = {
        "model": CHAT_MODEL,
        "messages": [
            {"role": "system", "content": SAGE_STYLE_PROMPT},
            {"role": "user", "content": english_text},
        ],
        "stream": False,
        "think": False,
        "keep_alive": "30m",
        "options": {"temperature": 0.2, "num_ctx": 2048, "num_predict": 160},
    }

    try:
        timeout = min(15, OLLAMA_TIMEOUT)
        response = post_chat(payload, timeout=timeout)
        response.raise_for_status()
        content = response.json().get("message", {}).get("content", "").strip()
        if "</think>" in content:
            content = content.split("</think>")[-1].strip()
        if not content:
            return english_text

        legacy_prefixes = {
            "分析": "報告", "ブンセキ": "報告", "カイ": "回答",
            "コク": "告知", "告": "告知", "回": "回答",
        }
        for opener, replacement in legacy_prefixes.items():
            if content.startswith(opener) and len(content) > len(opener) and content[len(opener)] in "。、:：, ":
                remainder = content[len(opener):].lstrip("。、:：, ")
                content = (replacement + "。" if replacement else "") + remainder
                break
        return content.strip()
    except (requests.RequestException, ValueError, AttributeError) as exc:
        logger.warning("Translation unavailable; using the English response: %s", exc)
        return english_text
