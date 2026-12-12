from __future__ import annotations

import hmac
import os
from dataclasses import dataclass
from typing import Literal

from fastapi import Header, HTTPException, status

Role = Literal["claimant", "underwriter", "admin"]

_ROLE_RANK: dict[Role, int] = {
    "claimant": 1,
    "underwriter": 2,
    "admin": 3,
}


@dataclass(frozen=True)
class Principal:
    key_id: str
    role: Role


def _load_key_registry() -> dict[str, Principal]:
    """Load API keys from env if configured, with safe local/test defaults."""
    raw = os.environ.get("VERITAS_API_KEYS_JSON")
    if raw:
        import json

        parsed = json.loads(raw)
        registry: dict[str, Principal] = {}
        for api_key, spec in parsed.items():
            if isinstance(spec, dict):
                role = spec.get("role", "claimant")
                key_id = spec.get("key_id", "env-key")
            else:
                role = str(spec)
                key_id = "env-key"
            if role not in _ROLE_RANK:
                raise ValueError(f"Invalid role '{role}' in VERITAS_API_KEYS_JSON")
            registry[str(api_key)] = Principal(key_id=str(key_id), role=role)  # type: ignore[arg-type]
        return registry

    return {
        "clk_claimant_demo_key": Principal(key_id="claimant-default", role="claimant"),
        "uwk_underwriter_demo_key": Principal(key_id="underwriter-default", role="underwriter"),
        "adk_admin_demo_key": Principal(key_id="admin-default", role="admin"),
    }


def authenticate_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> Principal:
    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header.",
        )

    registry = _load_key_registry()
    for configured_key, principal in registry.items():
        if hmac.compare_digest(x_api_key, configured_key):
            return principal

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid X-API-Key.",
    )


def require_role(minimum_role: Role):
    min_rank = _ROLE_RANK[minimum_role]

    def _dependency(principal: Principal = Header(default=None)) -> Principal:
        raise RuntimeError("Use authenticate_api_key dependency first.")

    async def _role_guard(
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> Principal:
        principal = authenticate_api_key(x_api_key=x_api_key)
        if _ROLE_RANK[principal.role] < min_rank:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{principal.role}' is not authorized; requires '{minimum_role}'.",
            )
        return principal

    _ = _dependency
    return _role_guard
