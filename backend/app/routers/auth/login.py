"""Login endpoint for operator authentication."""
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from typing import Optional
import jwt
import os
from datetime import datetime, timedelta

router = APIRouter(prefix="/login", tags=["auth"])

# Demo operator credentials - these should match what's seeded in the database
# or configured via environment. For now we use a simple check against the
# SECRET_KEY configured in the app.
DEMO_OPERATOR_EMAIL = "operator@oilspill.local"
DEMO_OPERATOR_PASSWORD = "demo-operator-123"


class LoginRequest(BaseModel):
    email: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


def _get_jwt_secret() -> str:
    """Get JWT secret from environment, fallback to app SECRET_KEY."""
    return os.getenv("JWT_SECRET_KEY") or os.getenv("SECRET_KEY") or ""


def _create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a JWT access token."""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire, "iat": datetime.utcnow()})
    secret = _get_jwt_secret()
    if not secret:
        raise ValueError("JWT secret key not configured")
    encoded = jwt.encode(to_encode, secret, algorithm="HS256")
    return encoded


@router.post("", response_model=LoginResponse, status_code=status.HTTP_200_OK)
async def login(request: LoginRequest):
    """Authenticate operator and return JWT.
    
    On success: store JWT in localStorage as "token" via frontend.
    On failure: return 401 with detail.
    """
    # Validate credentials
    if request.email != DEMO_OPERATOR_EMAIL or request.password != DEMO_OPERATOR_PASSWORD:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Create JWT token
    access_token = _create_access_token({"sub": request.email, "role": "operator"})
    
    return {"access_token": access_token, "token_type": "bearer"}
