"""Signup, login and logout."""

from fastapi import APIRouter, Request

from twiggy.transport.auth import Auth, CurrentUser
from twiggy.transport.cookies import end_session, keep_session, session_id_from
from twiggy_schemas.user import LoginRequest, SignupRequest, UserSummary

router = APIRouter(prefix="/auth")


@router.post("/signup", status_code=201)
async def signup(body: SignupRequest, request: Request, auth: Auth) -> UserSummary:
    done = await auth.signup(body.email, body.password, replaces=session_id_from(request))
    keep_session(request, done.session_id)
    return done.user


@router.post("/login")
async def login(body: LoginRequest, request: Request, auth: Auth) -> UserSummary:
    done = await auth.login(body.email, body.password, replaces=session_id_from(request))
    keep_session(request, done.session_id)
    return done.user


@router.post("/logout", status_code=204)
async def logout(user: CurrentUser, request: Request, auth: Auth) -> None:
    if session_id := session_id_from(request):
        await auth.logout(session_id)
    end_session(request)
