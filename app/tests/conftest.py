"""
app/tests/conftest.py
──────────────────────
Shared pytest fixtures for the entire test suite.

Key design decisions:
- Uses an in-memory SQLite database (faster, fully isolated, discarded after tests)
- Overrides get_db dependency so routes use the test session
- Provides a TestClient that exercises the full middleware + exception-handler stack
- Each test function gets a fresh transaction that's rolled back after the test
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

from app.database.session import Base, get_db

# ── Test Database ──────────────────────────────────────────────────────────────
# Using a file-based SQLite test DB to avoid in-memory isolation issues
# when the engine is shared across the session fixture scope.
TEST_DATABASE_URL = "sqlite:///./test_social_studio.db"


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
    """Provide a test database session that is rolled back after each test.

    This ensures complete test isolation without needing to recreate tables.
    """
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
    """Return a TestClient wired to the test database session.

    The get_db dependency is overridden to inject db_session so all
    routes operate on the same isolated test transaction.
    """
    # Import here to avoid import-time side effects at module collection
    from app.main import create_app

    application = create_app()
    application.dependency_overrides[get_db] = lambda: db_session

    with TestClient(application, raise_server_exceptions=True) as test_client:
        yield test_client
