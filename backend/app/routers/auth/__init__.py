"""Authentication API router."""
from fastapi import APIRouter, HTTPException, status

router = APIRouter(prefix="/api/auth", tags=["auth"])
