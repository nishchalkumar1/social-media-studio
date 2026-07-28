"""
app/tests/test_security.py
──────────────────────────
Unit tests for cryptography and webhook verification functions.
"""
import pytest
from cryptography.fernet import Fernet
import hmac
import hashlib

from app.core.security import encrypt_token, decrypt_token, verify_webhook_signature
from app.core.exceptions import EncryptionError, WebhookVerificationError
from app.core.settings import get_settings


@pytest.fixture
def test_key():
    return Fernet.generate_key().decode("utf-8")


@pytest.fixture
def patch_settings(monkeypatch, test_key):
    settings = get_settings()
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", test_key)
    monkeypatch.setattr(settings, "WEBHOOK_SECRET", "test-secret")
    # Need to clear cache if testing settings changes deeply, but patching the instance works here
    # because get_settings() returns the same cached instance.
    return settings


# ── Encryption Tests ──────────────────────────────────────────────────────────

def test_encrypt_decrypt_success(patch_settings):
    original_token = "my-super-secret-oauth-token-123"
    
    encrypted = encrypt_token(original_token)
    assert encrypted != original_token
    
    decrypted = decrypt_token(encrypted)
    assert decrypted == original_token


def test_encrypt_missing_key(monkeypatch, patch_settings):
    monkeypatch.setattr(patch_settings, "ENCRYPTION_KEY", "")
    
    with pytest.raises(EncryptionError, match="not configured"):
        encrypt_token("token")


def test_encrypt_invalid_key_format(monkeypatch, patch_settings):
    monkeypatch.setattr(patch_settings, "ENCRYPTION_KEY", "invalid-key")
    
    with pytest.raises(EncryptionError, match="format"):
        encrypt_token("token")


def test_decrypt_invalid_token(patch_settings):
    with pytest.raises(EncryptionError, match="failed"):
        decrypt_token("not-a-valid-token")


def test_decrypt_wrong_key(monkeypatch, patch_settings):
    encrypted = encrypt_token("my-token")
    
    # Change the key
    monkeypatch.setattr(patch_settings, "ENCRYPTION_KEY", Fernet.generate_key().decode("utf-8"))
    
    with pytest.raises(EncryptionError, match="failed"):
        decrypt_token(encrypted)


# ── Webhook Signature Tests ───────────────────────────────────────────────────

def test_verify_webhook_signature_success(patch_settings):
    payload = b'{"status": "published"}'
    mac = hmac.new(b"test-secret", msg=payload, digestmod=hashlib.sha256)
    signature = f"sha256={mac.hexdigest()}"
    
    # Should not raise
    verify_webhook_signature(payload, signature)


def test_verify_webhook_signature_missing(patch_settings):
    payload = b'{"status": "published"}'
    
    with pytest.raises(WebhookVerificationError, match="Missing"):
        verify_webhook_signature(payload, "")


def test_verify_webhook_signature_wrong_format(patch_settings):
    payload = b'{"status": "published"}'
    mac = hmac.new(b"test-secret", msg=payload, digestmod=hashlib.sha256)
    signature = f"md5={mac.hexdigest()}"
    
    with pytest.raises(WebhookVerificationError, match="Unsupported"):
        verify_webhook_signature(payload, signature)


def test_verify_webhook_signature_mismatch(patch_settings):
    payload = b'{"status": "published"}'
    # Wrong secret
    mac = hmac.new(b"wrong-secret", msg=payload, digestmod=hashlib.sha256)
    signature = f"sha256={mac.hexdigest()}"
    
    with pytest.raises(WebhookVerificationError, match="mismatch"):
        verify_webhook_signature(payload, signature)
