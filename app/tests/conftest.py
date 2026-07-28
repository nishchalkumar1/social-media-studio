"""
app/tests/conftest.py
──────────────────────
Shared pytest fixtures for the entire test suite.

Key design decisions:
- Uses a file-based SQLite test DB (faster than in-memory for session scope)
- Overrides get_db dependency so routes use the test session
- Provides a TestClient that exercises the full middleware + exception-handler stack
- Each test function gets a fresh transaction rolled back after the test
- Globally mocks the AI provider so tests never make real API calls
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

from app.database.session import Base, get_db

# ── Test Database ──────────────────────────────────────────────────────────────
TEST_DATABASE_URL = "sqlite:///./test_social_studio.db"


# ── Mock AI Provider (used globally for all tests) ────────────────────────────

class _MockAIProvider:
    """Deterministic AI mock that returns a canned caption string.

    Injected globally so that any test calling POST /campaigns does NOT
    make real Gemini/OpenAI network calls.
    """

    @property
    def provider_name(self) -> str:
        return "mock/test"

    def generate_text(self, prompt: str) -> str:
        # Return a short, platform-agnostic stub caption
        return "Mock caption generated for testing purposes. #test"


_GLOBAL_MOCK_PROVIDER = _MockAIProvider()


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def test_engine():
    """Create a test engine and all tables once for the session."""
    engine = create_engine(
        TEST_DATABASE_URL,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture
def db_session(test_engine) -> Session:
    """Provide a test database session rolled back after each test."""
    TestingSessionLocal = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def client(db_session: Session) -> TestClient:
    """Return a TestClient wired to the test database and mock AI provider.

    Overrides:
        - get_db       → test session (per-test rollback isolation)
        - get_ai_provider → mock provider (no real API calls in any test)
    """
    from app.main import create_app
    from app.api.deps import get_ai_provider

    application = create_app()
    application.dependency_overrides[get_db] = lambda: db_session
    application.dependency_overrides[get_ai_provider] = lambda: _GLOBAL_MOCK_PROVIDER

    with TestClient(application, raise_server_exceptions=True) as test_client:
        yield test_client
