import logging
import os

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator

from app.api.dependencies.auth import get_current_user, normalize_role
from app.api.chatbot.gemini_service import (
    DEFAULT_MODEL,
    GeminiNotConfiguredError,
    generate_chat_reply,
)
from app.api.chatbot.tool_registry import get_available_tools
from app.db.models.user import User

logger = logging.getLogger(__name__)
router = APIRouter()


class ChatHistoryMessage(BaseModel):
    role: str
    content: str = Field(min_length=1, max_length=4000)

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        if value not in {"user", "model"}:
            raise ValueError("History role must be 'user' or 'model'")
        return value


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[ChatHistoryMessage] = Field(default_factory=list, max_length=20)


@router.get("/tools")
def get_chatbot_tools(current_user: User = Depends(get_current_user)):
    """Return the chatbot tools available to the authenticated user's role."""
    return {
        "user": {"id": current_user.id, "role": current_user.role},
        "tools": get_available_tools(current_user.role),
    }


@router.post("/chat")
def chat_with_assistant(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
):
    """Send a role-aware message using the authenticated user's session."""
    history = [
        {"role": item.role, "content": item.content}
        for item in request.history
    ]
    available_tools = get_available_tools(current_user.role)

    try:
        reply = generate_chat_reply(
            request.message,
            history,
            user_role=normalize_role(current_user.role),
            available_tools=available_tools,
        )
    except GeminiNotConfiguredError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI assistant is not configured. Please contact the administrator.",
        )
    except Exception:
        logger.exception("Gemini chat request failed for user_id=%s", current_user.id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI assistant is temporarily unavailable. Please try again.",
        )

    return {
        "reply": reply,
        "model": os.getenv("GEMINI_MODEL", DEFAULT_MODEL),
    }
