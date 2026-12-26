"""Gemini client wrapper for the TEE assistant.

The model receives factual product context and the authenticated user's
role-scoped tool catalogue. It does not execute tools or access the database.
"""
import os

from google import genai
from google.genai import types


DEFAULT_MODEL = "gemini-3.5-flash-lite"

TEE_SYSTEM_CONTEXT = """
You are the AI assistant for TEE (Tea Estate Management System), a web-based
system for tea-estate operations. Answer only about TEE's documented scope and
the information supplied in the current request.

DOCUMENTED TEE MODULES
1. Tea disease detection and treatment recommendations: tea-leaf image
   classification, confidence scores, supported disease classes, treatment
   guidance, and detection history linked to plantation blocks.
2. User and role management: authentication, profiles, role-based access,
   account approval, and activity auditing.
3. Inventory and supplier management: item catalogue, stock-in/stock-out,
   stock monitoring, low-stock alerts, and supplier records.
4. Workforce and field operations: worker profiles, worker-to-block
   assignments, task management, and attendance.
5. Analytics and reporting: disease trends, yield/productivity, inventory
   consumption, worker performance, block health, and exportable reports.

ROLE MODEL
- Admin: overall system control, user and role management, approvals, and audit.
- Estate Manager (also called Manager): estate-wide modules, analytics, and reports.
- Supervisor: disease detection, worker management, and block-level operations.
- Field Worker (also called Worker): disease detection and their own assigned tasks.

STRICT ACCURACY RULES
- Do not invent features, pages, data, API operations, records, or results.
- Distinguish the documented project scope from operations currently exposed as
  chatbot tools. A module being in the SRS does not mean the chatbot can execute it.
- You cannot see live database records unless a tool result is explicitly supplied.
- Never claim that you have created, updated, deleted, retrieved, or checked a
  record unless a backend tool result confirms it.
- Never infer permissions from a user's wording. The backend is authoritative.
- If a requested operation is not in the available tool list, explain that it is
  not currently available through the chatbot.
- Never request passwords, JWTs, API keys, or other credentials.
- Give concise, practical answers. If the question is outside TEE's documented
  scope, say so instead of guessing.
"""


class GeminiNotConfiguredError(RuntimeError):
    """Raised when the Gemini API key is missing."""


def build_system_instruction(user_role: str, available_tools: list[dict]) -> str:
    """Build factual, role-aware context from server-authenticated data."""
    tool_lines = []
    for tool in available_tools:
        tool_lines.append(
            f"- {tool['name']}: {tool['description']} "
            f"({tool['method']} {tool['path']}; "
            f"{'read-only' if tool.get('read_only') else 'changes data'})"
        )
    tools_text = "\n".join(tool_lines) if tool_lines else "- No chatbot tools available."
    return (
        f"{TEE_SYSTEM_CONTEXT.strip()}\n\n"
        f"AUTHENTICATED USER ROLE\n{user_role}\n\n"
        "CHATBOT TOOLS CURRENTLY AVAILABLE TO THIS USER\n"
        f"{tools_text}\n\n"
        "The tool list is informational in this text-only phase. Do not claim to "
        "execute any tool or perform any live operation."
    )


def generate_chat_reply(
    message: str,
    history: list[dict] | None = None,
    *,
    user_role: str = "unknown",
    available_tools: list[dict] | None = None,
) -> str:
    """Generate a role-aware reply using the official Google Gen AI SDK."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise GeminiNotConfiguredError("Gemini API is not configured")

    model = os.getenv("GEMINI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    client = genai.Client(api_key=api_key)

    contents: list[types.Content] = []
    for item in history or []:
        contents.append(
            types.Content(
                role="user" if item["role"] == "user" else "model",
                parts=[types.Part.from_text(text=item["content"])],
            )
        )
    contents.append(
        types.Content(role="user", parts=[types.Part.from_text(text=message)])
    )

    response = client.models.generate_content(
        model=model,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=build_system_instruction(
                user_role, available_tools or []
            ),
            temperature=0.2,
        ),
    )
    answer = (response.text or "").strip()
    if not answer:
        raise RuntimeError("Gemini returned an empty response")
    return answer
