"""Auth API (Task 5.1): the single public route - everything else needs a token."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.core.security import create_token, verify_operator_credentials
from app.schemas.auth import LoginRequest, TokenOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
def login(body: LoginRequest) -> TokenOut:
    """Exchange operator credentials for a JWT (12 h TTL). 401 on bad creds."""
    if not verify_operator_credentials(body.username, body.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid username or password",
        )
    return TokenOut(token=create_token(body.username))