import pytest

from app.api.chatbot import gemini_service


def test_generate_chat_reply_requires_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(gemini_service.GeminiNotConfiguredError):
        gemini_service.generate_chat_reply("Hello")


def test_generate_chat_reply_uses_sdk_and_returns_text(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    class FakeModels:
        def generate_content(self, **kwargs):
            assert kwargs["model"] == gemini_service.DEFAULT_MODEL
            assert kwargs["config"].system_instruction == gemini_service.SYSTEM_INSTRUCTION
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
