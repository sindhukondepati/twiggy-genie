"""Per-request Bearer JWT authentication middleware and ContextVar for MCP."""

from __future__ import annotations

import json
from collections.abc import Callable
from contextvars import ContextVar

from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.security import TokenValidationError, decode_access_token
from app.models import User

current_mcp_user_id: ContextVar[str | None] = ContextVar("current_mcp_user_id", default=None)


class MCPAuthError(Exception):
    """Raised when an MCP tool call lacks valid Bearer JWT authentication."""


def _extract_authorization_header(scope: Scope) -> str | None:
    for key, value in scope.get("headers", []):
        if key.lower() == b"authorization":
            return value.decode("latin-1")
    return None


def _authenticate_bearer_header(
    auth_header: str,
    session_factory: Callable[[], Session],
) -> str:
    """Validate Authorization: Bearer <jwt> using existing Phase 2 JWT security."""
    parts = auth_header.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise MCPAuthError("Invalid Authorization header. Expected 'Bearer <token>'.")

    token = parts[1].strip()
    try:
        payload = decode_access_token(token)
    except TokenValidationError as exc:
        raise MCPAuthError(str(exc)) from exc

    user_id = payload["sub"]
    with session_factory() as db:
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            raise MCPAuthError("Authenticated user account not found or inactive.")
    return user_id


def require_mcp_user(db: Session) -> User:
    """Resolve the active User strictly from the validated per-request Bearer JWT."""
    user_id = current_mcp_user_id.get()
    if not user_id:
        raise MCPAuthError(
            "Authentication required. Provide a valid 'Authorization: Bearer <jwt>' header."
        )
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise MCPAuthError("Authenticated user account not found or inactive.")
    return user


async def _send_unauthorized(send: Send, message: str) -> None:
    body = json.dumps(
        {
            "error": {
                "code": "UNAUTHORIZED",
                "message": message,
            }
        }
    ).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": 401,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"www-authenticate", b'Bearer realm="twiggy-genie-mcp"'),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class MCPAuthASGIApp:
    """ASGI wrapper validating Bearer JWT independently on every /mcp request.

    - If an Authorization header is present, it MUST be a valid Bearer JWT for an
      active user; otherwise HTTP 401 is returned immediately.
    - If omitted, initialize/tools-list and public catalog tools remain reachable,
      while all user-specific tools fail closed via `require_mcp_user`.
    """

    def __init__(self, inner_app: ASGIApp, session_factory: Callable[[], Session]) -> None:
        self.inner_app = inner_app
        self.session_factory = session_factory

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.inner_app(scope, receive, send)
            return

        auth_header = _extract_authorization_header(scope)
        user_id: str | None = None
        if auth_header is not None:
            try:
                user_id = _authenticate_bearer_header(auth_header, self.session_factory)
            except MCPAuthError as exc:
                await _send_unauthorized(send, str(exc))
                return

        token = current_mcp_user_id.set(user_id)
        try:
            await self.inner_app(scope, receive, send)
        finally:
            current_mcp_user_id.reset(token)
