"""
app/tests/test_auth.py
──────────────────────
Integration tests for the OAuth token endpoints.
"""
from app.models.oauth_token import OAuthToken
from app.core.security import decrypt_token


def test_save_token_creates_new(client, db_session, monkeypatch):
    """Test saving a brand new token."""
    from app.core.settings import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", "uE2H5lDqN-v5h2O5Gk-v1J_J9Z2mZ2N2uE2H5lDqN-v=")
    
    response = client.post("/auth/tokens", json={"platform": "instagram", "token": "secret123"})
    assert response.status_code == 200
    
    token = db_session.query(OAuthToken).filter_by(platform="instagram").first()
    assert token is not None
    assert token.encrypted_token != "secret123"
    
    # Verify decryption
    decrypted = decrypt_token(token.encrypted_token)
    assert decrypted == "secret123"


def test_save_token_updates_existing(client, db_session, monkeypatch):
    """Test updating an existing token."""
    from app.core.settings import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", "uE2H5lDqN-v5h2O5Gk-v1J_J9Z2mZ2N2uE2H5lDqN-v=")
    
    # First save
    client.post("/auth/tokens", json={"platform": "x", "token": "old_secret"})
    
    # Second save (update)
    response = client.post("/auth/tokens", json={"platform": "x", "token": "new_secret"})
    assert response.status_code == 200
    
    tokens = db_session.query(OAuthToken).filter_by(platform="x").all()
    assert len(tokens) == 1
    
    decrypted = decrypt_token(tokens[0].encrypted_token)
    assert decrypted == "new_secret"
