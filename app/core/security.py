"""
app/core/security.py
────────────────────
Provides cryptographic primitives for token encryption and webhook verification.

Token encryption: Uses Fernet (AES-128-CBC with HMAC-SHA256 signature).
Webhook verification: Uses HMAC-SHA256 comparing against WEBHOOK_SECRET.
"""
import hmac
import hashlib
from cryptography.fernet import Fernet, InvalidToken

from app.core.exceptions import EncryptionError, WebhookVerificationError
from app.core.settings import get_settings


def encrypt_token(plain_token: str) -> str:
    """Encrypt an OAuth token using the application's ENCRYPTION_KEY.

    Args:
        plain_token: The plaintext token.

    Returns:
        The url-safe base64-encoded encrypted token string.
        
    Raises:
        EncryptionError: If ENCRYPTION_KEY is not set or invalid.
    """
    settings = get_settings()
    if not settings.ENCRYPTION_KEY:
        raise EncryptionError("ENCRYPTION_KEY is not configured.")
    
    try:
        f = Fernet(settings.ENCRYPTION_KEY.encode("utf-8"))
        return f.encrypt(plain_token.encode("utf-8")).decode("utf-8")
    except ValueError as exc:
        raise EncryptionError("Invalid ENCRYPTION_KEY format. Must be 32 url-safe base64-encoded bytes.") from exc
    except Exception as exc:
        raise EncryptionError(f"Encryption failed: {exc}") from exc


def decrypt_token(encrypted_token: str) -> str:
    """Decrypt a token back to plaintext.

    Args:
        encrypted_token: The encrypted token string.

    Returns:
        The decrypted plaintext token.
        
    Raises:
        EncryptionError: If decryption fails (e.g. wrong key, tampered data).
    """
    settings = get_settings()
    if not settings.ENCRYPTION_KEY:
        raise EncryptionError("ENCRYPTION_KEY is not configured.")
        
    try:
        f = Fernet(settings.ENCRYPTION_KEY.encode("utf-8"))
        return f.decrypt(encrypted_token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise EncryptionError("Token decryption failed. Data may be tampered or ENCRYPTION_KEY changed.") from exc
    except Exception as exc:
        raise EncryptionError(f"Decryption failed: {exc}") from exc


def verify_webhook_signature(payload: bytes, signature: str) -> None:
    """Verify the HMAC-SHA256 signature of an incoming webhook.

    Args:
        payload: The raw bytes of the request body.
        signature: The signature provided in the 'X-Hub-Signature-256' header.
                   Expected format: 'sha256=<hex_digest>'

    Raises:
        WebhookVerificationError: If the signature is missing, malformed, or invalid.
    """
    settings = get_settings()
    
    if not signature:
        raise WebhookVerificationError("Missing webhook signature header.")
        
    if not signature.startswith("sha256="):
        raise WebhookVerificationError(f"Unsupported signature format: {signature}")

    # Extract the hex digest from 'sha256=...'
    provided_digest = signature[7:]
    
    # Calculate expected HMAC
    mac = hmac.new(
        settings.WEBHOOK_SECRET.encode("utf-8"),
        msg=payload,
        digestmod=hashlib.sha256,
    )
    expected_digest = mac.hexdigest()
    
    # hmac.compare_digest defends against timing attacks
    if not hmac.compare_digest(provided_digest, expected_digest):
        raise WebhookVerificationError("Webhook signature mismatch.")
