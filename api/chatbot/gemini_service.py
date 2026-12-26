"""Gemini client wrapper for the TEE assistant.

This first integration is text-only. Tool execution is deliberately kept out of
the model client until the server-side authorization/execution layer is added.
"""
import os

from google import genai
from google.genai import types


DEFAULT_MODEL = "gemini-3.5-flash-lite"
SYSTEM_INSTRUCTION = (
    "You are the TEE (Tea Estate Management) assistant. "
    "Help authenticated estate users understand the TEE system and their work. "
    "Do not claim to have read or changed live system records. "
    "If a user asks you to perform an operation, explain that this capability "
    "is not enabled yet. Never ask for passwords, access tokens, or API keys."
)


class GeminiNotConfiguredError(RuntimeError):
    """Raised when the Gemini API key is missing."""


def generate_chat_reply(message: str, history: list[dict] | None = None) -> str:
    """Generate a reply using the official Google Gen AI SDK."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise GeminiNotConfiguredError("Gemini API is not configured")

    model = os.getenv("GEMINI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    client = genai.Client(api_key=api_key)

    contents: list[types.Content] = []
    for item in history or []:
        role = item["role"]
        contents.append(
            types.Content(
                role="user" if role == "user" else "model",
                parts=[types.Part.from_text(text=item["content"])],
            )
        )
    contents.append(
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=message)],
        )
    )

    response = client.models.generate_content(
        model=model,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.4,
        ),
    )
    answer = (response.text or "").strip()
    if not answer:
        raise RuntimeError("Gemini returned an empty response")
    return answer
