from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from fastapi.responses import HTMLResponse
from motor.motor_asyncio import AsyncIOMotorDatabase
from src.core.rate_limiter import limiter, user_key
import src.services.authentication.auth as auth_service
from src.db.mongo_db import get_db
from src.schemas.users import (
    UserLoginRequest,
    UserLoginResponse,
    UserRefreshTokenRequest,
    UserRefreshTokenResponse,
    UserRegisterRequest,
    UserRegisterResponse,
)

router = APIRouter()


@router.post("/register", response_model=UserRegisterResponse, status_code=201)
@limiter.limit("3/hour", key_func=user_key)
async def register(
    request: Request,
    payload: UserRegisterRequest, background_tasks: BackgroundTasks, db: AsyncIOMotorDatabase = Depends(get_db)
):
    """User registration endpoint."""

    response = await auth_service.register_user(payload, db, background_tasks)
    return response


@router.get("/verify-email", status_code=200, response_class=HTMLResponse)
@limiter.limit("10/minute", key_func=user_key)
async def verify_email(
    request: Request,
    token: str = Query(..., description="The email verification token sent to the user's email."),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Email verification endpoint."""

    return await auth_service.verify_email(token, db)


@router.post("/login", response_model=UserLoginResponse)
@limiter.limit("10/minute", key_func=user_key)
async def login(request: Request, payload: UserLoginRequest, db: AsyncIOMotorDatabase = Depends(get_db)):
    """User login endpoint."""

    response = await auth_service.login_user(payload, request, db)
    return response


@router.post("/refresh-token", response_model=UserRefreshTokenResponse)
@limiter.limit("10/minute", key_func=user_key)
async def refresh_token(request: Request, data: UserRefreshTokenRequest, db: AsyncIOMotorDatabase = Depends(get_db)):
    """Refresh JWT token endpoint."""

    response = await auth_service.refresh_token(data, db)
    return response


@router.post("/logout", response_model=dict, status_code=200)
@limiter.limit("10/minute", key_func=user_key)
async def logout(request: Request, payload: UserRefreshTokenRequest, db: AsyncIOMotorDatabase = Depends(get_db)):
    """User logout endpoint."""

    return await auth_service.logout_user(payload, db)
