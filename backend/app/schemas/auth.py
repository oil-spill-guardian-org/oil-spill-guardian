"""Pydantic models for auth endpoints (Task 5.1)."""
from pydantic import BaseModel


class LoginRequest(BaseModel):
    username: str = ""
    password: str = ""


class TokenOut(BaseModel):
    token: str