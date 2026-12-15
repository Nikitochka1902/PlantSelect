from hmac import compare_digest
from threading import Lock
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from plantselect.modules.identity.application import (
    SESSION_TTL, Login, Logout, Register, SetRoles, csrf_token,
)
from plantselect.modules.identity.domain import Forbidden, Principal, RateLimited, Role, User


COOKIE = "plantselect_session"
router = APIRouter(prefix="/api/v1")


class LoginLimiter:
    def __init__(self):
        self.lock = Lock()
        self.window = -1
        self.counts: dict[str, int] = {}

    def check(self, client: str):
        window = int(monotonic() // 60)
        with self.lock:
            if window != self.window:
                self.window = window
                self.counts.clear()
            if client not in self.counts and len(self.counts) >= 10_000:
                raise RateLimited("Too many authentication requests")
            count = self.counts.get(client, 0)
            if count >= 10:
                raise RateLimited("Too many authentication requests")
            self.counts[client] = count + 1


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=1, max_length=128, repr=False)


class Registration(Credentials):
    password: str = Field(min_length=12, max_length=128, repr=False)


class RoleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    roles: frozenset[Role]
    expected_version: Annotated[int, Field(alias="expectedVersion", ge=1, strict=True)]


class UserPublic(BaseModel):
    id: UUID
    email: str
    roles: list[Role]
    version: int


class UserPage(BaseModel):
    items: list[UserPublic]
    nextCursor: UUID | None


def public_user(user):
    return UserPublic(id=user.id, email=user.email, roles=sorted(user.roles), version=user.version)


def authenticated(request: Request) -> User:
    return request.app.state.identity.current_user(request.cookies.get(COOKIE))


def csrf_protected(
    request: Request,
    user: Annotated[User, Depends(authenticated)],
    supplied: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> User:
    expected = csrf_token(request.cookies[COOKIE])
    if not supplied or not compare_digest(supplied.encode(), expected.encode()):
        raise Forbidden("Invalid CSRF token")
    return user


def protect_authentication(request):
    request.app.state.auth_limiter.check(request.client.host if request.client else "unknown")


@router.post("/auth/register", status_code=201)
def register(body: Registration, request: Request) -> UserPublic:
    protect_authentication(request)
    return public_user(request.app.state.bus.execute(Register(body.email.lower(), body.password)))


@router.post("/auth/login")
def login(body: Credentials, request: Request, response: Response) -> UserPublic:
    protect_authentication(request)
    user, token = request.app.state.bus.execute(Login(
        body.email.lower(), body.password, request.cookies.get(COOKIE),
    ))
    response.set_cookie(
        COOKIE, token, max_age=int(SESSION_TTL.total_seconds()), httponly=True,
        secure=request.app.state.secure_cookies, samesite="lax", path="/api/v1",
    )
    response.headers["X-CSRF-Token"] = csrf_token(token)
    response.headers["Cache-Control"] = "no-store"
    return public_user(user)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, _: Annotated[User, Depends(csrf_protected)]) -> Response:
    request.app.state.bus.execute(Logout(request.cookies[COOKIE]))
    response = Response(status_code=204)
    response.delete_cookie(
        COOKIE, path="/api/v1", secure=request.app.state.secure_cookies,
        httponly=True, samesite="lax",
    )
    return response


@router.get("/users/me")
def me(request: Request, response: Response, user: Annotated[User, Depends(authenticated)]) -> UserPublic:
    response.headers["X-CSRF-Token"] = csrf_token(request.cookies[COOKIE])
    response.headers["Cache-Control"] = "no-store"
    return public_user(user)


@router.get("/users")
def list_users(
    request: Request,
    actor: Annotated[User, Depends(authenticated)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: UUID | None = None,
    status: Literal["active", "inactive"] | None = None,
    role: Role | None = None,
) -> UserPage:
    users = request.app.state.identity.list_users(
        actor=Principal(actor.id, actor.roles), limit=limit + 1, after=cursor,
        active=None if status is None else status == "active", role=role,
    )
    return UserPage(
        items=[public_user(user) for user in users[:limit]],
        nextCursor=users[limit - 1].id if len(users) > limit else None,
    )


@router.patch("/users/{user_id}/roles")
def set_roles(
    user_id: UUID, body: RoleChange, request: Request,
    actor: Annotated[User, Depends(csrf_protected)],
) -> UserPublic:
    user = request.app.state.bus.execute(SetRoles(
        Principal(actor.id, actor.roles), user_id, body.roles, body.expected_version,
    ))
    return public_user(user)
