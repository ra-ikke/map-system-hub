"""Explicit reviewer role policy for the optional direct-review replay proof."""

from dataclasses import dataclass


def positive_id(value, maximum):
    if isinstance(value, str) and 0 < len(value) <= 19 and value.isascii() and value.isdecimal():
        value = int(value)
    return value if type(value) is int and 0 < value <= maximum else None


@dataclass(frozen=True)
class Reviewer:
    user_id: int
    guild_id: int


class ReviewAccessDenied(Exception):
    def __init__(self, code, status):
        super().__init__(code)
        self.code = code
        self.status = status


class ReviewAuthorizer:
    def __init__(self, *, guild_id, allowed_role_ids, resolve_token, fetch_role_ids):
        if not allowed_role_ids:
            raise ValueError("Configure at least one explicit reviewer role")
        self.guild_id = guild_id
        self.allowed_role_ids = frozenset(allowed_role_ids)
        self.resolve_token = resolve_token
        self.fetch_role_ids = fetch_role_ids

    async def authorize(self, token, claimed_id=None):
        if not isinstance(token, str) or not token.strip():
            raise ReviewAccessDenied("reviewer_auth_required", 401)
        try:
            reviewer = await self.resolve_token(token.strip())
        except (TimeoutError, OSError):
            raise ReviewAccessDenied("reviewer_authorization_unavailable", 503) from None
        if reviewer is None:
            raise ReviewAccessDenied("reviewer_auth_required", 401)
        if reviewer.guild_id != self.guild_id:
            raise ReviewAccessDenied("reviewer_guild_mismatch", 403)
        if claimed_id is not None and positive_id(claimed_id, 2**64 - 1) != reviewer.user_id:
            raise ReviewAccessDenied("reviewer_identity_mismatch", 403)
        try:
            role_ids = await self.fetch_role_ids(self.guild_id, reviewer.user_id)
        except (TimeoutError, OSError):
            raise ReviewAccessDenied("reviewer_authorization_unavailable", 503) from None
        if role_ids is None or self.allowed_role_ids.isdisjoint(role_ids):
            raise ReviewAccessDenied("reviewer_role_required", 403)
        return reviewer.user_id
