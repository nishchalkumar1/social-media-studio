"""
app/services/ai_providers/mock.py
───────────────────────────────────
Mock AI provider for testing without internet or API keys.
"""
from app.services.ai_providers.base import AIProvider
import time

class MockProvider(AIProvider):
    """Instantly returns a fake caption."""
    
    def __init__(self, **kwargs) -> None:
        pass

    @property
    def provider_name(self) -> str:
        return "mock"

    def generate_text(self, prompt: str) -> str:
        time.sleep(1) # simulate a tiny bit of latency
        return "This is a brilliantly generated AI caption from the MockProvider! 🚀✨ #Mock #Success"
