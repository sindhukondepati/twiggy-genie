"""Evaluation token provisioning endpoint for isolated automated/hidden evals."""

from __future__ import annotations

import secrets
import time
import uuid
from collections import defaultdict, deque
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.schemas.auth import SignupRequest
from app.schemas.eval import EvalTokenRequest, EvalTokenResponse
from app.schemas.profile import ProfilePatchRequest, ProfileResponse
from app.services.auth_service import signup_user
from app.services.profile_service import patch_profile
from app.models import User

router = APIRouter(prefix="/api/eval", tags=["evaluation"])

# Default coordinates per supported city so eval ETA/order flows behave realistically.
CITY_DEFAULT_COORDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}


class _SlidingWindowRateLimiter:
    """Lightweight in-memory per-IP rate limiter for eval token minting."""

    def __init__(self, window_seconds: float = 60.0) -> None:
        self._window_seconds = window_seconds
        self._lock = Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, max_requests: int) -> bool:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                return False
            bucket.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


eval_rate_limiter = _SlidingWindowRateLimiter(window_seconds=60.0)


@router.post("/token", response_model=EvalTokenResponse, status_code=status.HTTP_201_CREATED)
def create_eval_token(
    payload: EvalTokenRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> EvalTokenResponse:
    """Mint a Bearer JWT for a brand-new, isolated evaluation user account.

    - Always creates a unique synthetic account (`eval-<uuid>@eval.twiggy-genie.local`)
      with a random Argon2id-hashed password; cannot impersonate existing users.
    - Reuses existing signup_user() and patch_profile() services.
    - Never exposes password hashes, JWT secrets, or internal credentials.
    """
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    if not eval_rate_limiter.check(client_ip, settings.eval_token_rate_limit_per_minute):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Evaluation token rate limit exceeded. Please retry shortly.",
        )

    if (payload.delivery_lat is None) != (payload.delivery_lng is None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="delivery_lat and delivery_lng must both be provided or both be null.",
        )

    eval_suffix = uuid.uuid4().hex
    email = f"eval-{eval_suffix}@eval.example.com"
    random_password = secrets.token_urlsafe(32)
    full_name = f"Eval User {eval_suffix[:8]}"

    auth_res = signup_user(
        db,
        SignupRequest(email=email, password=random_password, full_name=full_name),
    )

    user = db.get(User, auth_res.user.id)
    assert user is not None

    lat = payload.delivery_lat
    lng = payload.delivery_lng
    if lat is None and lng is None and payload.city:
        coords = CITY_DEFAULT_COORDS.get(payload.city.lower())
        if coords is not None:
            lat, lng = coords

    address = payload.delivery_address or (
        f"Eval Address, {payload.city}" if payload.city else None
    )

    profile = patch_profile(
        db,
        user,
        ProfilePatchRequest(
            diet=payload.diet,
            allergens=payload.allergens,
            city=payload.city,
            default_budget=payload.budget,
            delivery_address=address,
            delivery_lat=lat,
            delivery_lng=lng,
        ),
    )

    return EvalTokenResponse(
        token=auth_res.access_token,
        access_token=auth_res.access_token,
        token_type=auth_res.token_type,
        expires_in=auth_res.expires_in,
        user=auth_res.user,
        profile=ProfileResponse.model_validate(profile),
    )
