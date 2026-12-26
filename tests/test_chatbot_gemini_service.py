import pytest

from app.api.chatbot import gemini_service


def test_generate_chat_reply_requires_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(gemini_service.GeminiNotConfiguredError):
        gemini_service.generate_chat_reply("Hello")


def test_build_system_instruction_contains_tee_scope_role_and_tools():
    instruction = gemini_service.build_system_instruction(
        "supervisor",
        [{
            "name": "list_workers",
            "description": "Retrieve workers in the estate.",
            "method": "GET",
            "path": "/api/workers",
            "read_only": True,
        }],
    )
    assert "Tea Estate Management System" in instruction
    assert "disease detection" in instruction.lower()
    assert "AUTHENTICATED USER ROLE\nsupervisor" in instruction
    assert "list_workers" in instruction
    assert "Do not invent features" in instruction


def test_generate_chat_reply_uses_sdk_and_returns_text(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    class FakeModels:
        def generate_content(self, **kwargs):
            assert kwargs["model"] == gemini_service.DEFAULT_MODEL
            prompt = kwargs["config"].system_instruction
            assert "Tea Estate Management System" in prompt
            assert "AUTHENTICATED USER ROLE\nunknown" in prompt
            return type("Response", (), {"text": "Hello from TEE"})()

    class FakeClient:
        def __init__(self, api_key):
            assert api_key == "test-key"
            self.models = FakeModels()

    monkeypatch.setattr(gemini_service.genai, "Client", FakeClient)
    result = gemini_service.generate_chat_reply(
        "Hello",
        [{"role": "user", "content": "Hi"}, {"role": "model", "content": "Hello"}],
    )
    assert result == "Hello from TEE"


def test_generate_chat_reply_rejects_empty_model_response(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    class FakeModels:
        def generate_content(self, **kwargs):
            return type("Response", (), {"text": "  "})()

    class FakeClient:
        def __init__(self, api_key):
            self.models = FakeModels()

    monkeypatch.setattr(gemini_service.genai, "Client", FakeClient)
    with pytest.raises(RuntimeError, match="empty response"):
        gemini_service.generate_chat_reply("Hello")
