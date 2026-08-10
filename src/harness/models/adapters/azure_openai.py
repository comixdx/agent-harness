"""Azure OpenAI adapter.

Azure OpenAI's chat-completions wire format is the same shape OpenAI itself
uses -- just a different URL layout (`/openai/deployments/{deployment}/...`)
and a Bearer token from Entra ID instead of a static API key. So this
subclasses `OpenAICompatAdapter` and only replaces `__init__`: everything
else (message encoding, SSE parsing, tool-call assembly) is unchanged.

Authentication is a signed-in Microsoft identity, not an env var: see
`sign_in()`. Without a `client_id` (see `ModelCaps.extra`), the interactive
login uses Azure's own documented multi-tenant "developer" app registration
(azure-identity's built-in default for exactly this scenario) rather than
one this project would have to register itself.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from ..capabilities import ModelCaps
from .openai_compat import OpenAICompatAdapter

DEFAULT_API_VERSION = "2024-10-21"
_SCOPE = "https://cognitiveservices.azure.com/.default"

_credential: Any = None


def _get_credential():
    global _credential
    if _credential is None:
        from azure.identity import InteractiveBrowserCredential, TokenCachePersistenceOptions

        try:
            _credential = InteractiveBrowserCredential(
                cache_persistence_options=TokenCachePersistenceOptions(name="harness-azure"),
            )
        except Exception:  # noqa: BLE001 -- any cache-init failure just means no persistence
            # No OS-backed cache available (e.g. no keychain on this system) --
            # still usable, just re-prompts for sign-in every process start.
            _credential = InteractiveBrowserCredential()
    return _credential


def reset_credential() -> None:
    """Test/logout hook: drop the cached credential so the next call re-authenticates."""
    global _credential
    _credential = None


def is_signed_in() -> bool:
    return _credential is not None


async def sign_in() -> str:
    """Open a browser to authenticate interactively. Returns the signed-in
    account's username (UPN/email) on success; raises on failure or timeout."""
    credential = _get_credential()

    def _do_sign_in() -> str:
        record = credential.authenticate(scopes=[_SCOPE])
        return record.username or ""

    return await asyncio.to_thread(_do_sign_in)


async def list_deployments(endpoint: str, api_version: str = DEFAULT_API_VERSION) -> list[str]:
    """List deployment names on this Azure OpenAI resource visible to whoever
    is currently signed in. Raises if nobody has signed in yet."""
    from azure.identity import get_bearer_token_provider

    if not is_signed_in():
        raise RuntimeError("not signed in to Azure -- call sign_in() first")

    token_provider = get_bearer_token_provider(_get_credential(), _SCOPE)
    token = await asyncio.to_thread(token_provider)

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(
            f"{endpoint.rstrip('/')}/openai/deployments",
            params={"api-version": api_version},
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()
        return [entry["id"] for entry in resp.json().get("data", []) if entry.get("id")]


class _EntraBearerAuth(httpx.Auth):
    """Refreshes the Authorization header from a cached Entra ID token on
    every request. `get_bearer_token_provider`'s callable only does network
    I/O once the cached token is within ~5 minutes of expiring."""

    def __init__(self, token_provider: Any) -> None:
        self._token_provider = token_provider

    async def async_auth_flow(self, request: httpx.Request):
        token = await asyncio.to_thread(self._token_provider)
        request.headers["Authorization"] = f"Bearer {token}"
        yield request


class AzureOpenAIAdapter(OpenAICompatAdapter):
    def __init__(self, caps: ModelCaps, client: httpx.AsyncClient | None = None) -> None:
        from azure.identity import get_bearer_token_provider

        self.caps = caps
        if client is not None:
            self._client = client
            return

        endpoint = (caps.base_url or "").rstrip("/")
        deployment = caps.extra.get("deployment") or caps.model
        api_version = str(caps.extra.get("api_version") or DEFAULT_API_VERSION)
        token_provider = get_bearer_token_provider(_get_credential(), _SCOPE)
        self._client = httpx.AsyncClient(
            base_url=f"{endpoint}/openai/deployments/{deployment}",
            params={"api-version": api_version},
            auth=_EntraBearerAuth(token_provider),
            timeout=httpx.Timeout(600.0, connect=10.0),
        )
