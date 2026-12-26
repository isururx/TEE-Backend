from fastapi import APIRouter, Depends

from app.api.dependencies.auth import get_current_user
from app.db.models.user import User
from app.api.chatbot.tool_registry import get_available_tools

router = APIRouter()


@router.get("/tools")
def get_chatbot_tools(current_user: User = Depends(get_current_user)):
    """Return the chatbot tools available to the authenticated user's role."""
    return {
        "user": {
            "id": current_user.id,
            "role": current_user.role,
        },
        "tools": get_available_tools(current_user.role),
    }
