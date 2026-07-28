"""
app/api/auth.py
───────────────
Endpoints for managing OAuth tokens for social platforms.
"""
from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from app.api.deps import DbSession
from app.core.security import encrypt_token
from app.models.oauth_token import OAuthToken

router = APIRouter()


class TokenCreate(BaseModel):
    platform: str = Field(..., description="Platform name, e.g., 'instagram' or 'x'")
    token: str = Field(..., description="Plaintext OAuth token")


@router.post(
    "/tokens",
    status_code=status.HTTP_200_OK,
    summary="Save OAuth Token",
    description="Securely encrypts and saves an OAuth token for a given platform.",
)
def save_token(payload: TokenCreate, db: DbSession):
    """Save or update an encrypted OAuth token."""
    encrypted = encrypt_token(payload.token)
    
    token_record = db.query(OAuthToken).filter_by(platform=payload.platform.lower()).first()
    
    if token_record:
        token_record.encrypted_token = encrypted
    else:
        token_record = OAuthToken(
            platform=payload.platform.lower(),
            encrypted_token=encrypted
        )
        db.add(token_record)
        
    db.commit()
    
    return {"message": f"Token for {payload.platform} saved securely."}
