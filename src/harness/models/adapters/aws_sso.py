"""AWS IAM Identity Center (SSO) sign-in for Bedrock.

Implements the same public, documented OAuth device-authorization grant that
`aws sso login` itself uses under the hood (`sso-oidc`: RegisterClient,
StartDeviceAuthorization, CreateToken) rather than shelling out to the AWS
CLI, so signing in doesn't require it to be installed. A start URL and
region are unavoidable inputs here -- unlike a consumer OAuth flow, AWS SSO
is inherently tied to the org's IAM Identity Center instance, which only the
org's AWS admin can hand out.

After the SSO access token is obtained, `sso:ListAccounts` / `ListAccountRoles`
let the caller discover which accounts/roles it grants, and
`sso:GetRoleCredentials` mints the short-lived IAM credentials Bedrock calls
are actually signed with.
"""

from __future__ import annotations

import asyncio
import time
import webbrowser
from dataclasses import dataclass


@dataclass
class DeviceAuthorization:
    verification_uri_complete: str
    user_code: str
    device_code: str
    client_id: str
    client_secret: str
    interval: int
    expires_in: int


@dataclass
class _SsoSession:
    access_token: str
    expiry: float  # time.time() seconds


@dataclass
class RoleCredentials:
    access_key_id: str
    secret_access_key: str
    session_token: str
    expiration_ms: int

    @property
    def expired(self) -> bool:
        return time.time() * 1000 >= self.expiration_ms - 60_000  # refresh a minute early


# Keyed by (start_url, region) / (start_url, region, account_id, role_name) -- a
# desktop app is single-user, so process-wide caches are fine (mirrors
# azure_openai's module-level credential cache).
_sessions: dict[tuple[str, str], _SsoSession] = {}
_credentials: dict[tuple[str, str, str, str], RoleCredentials] = {}


def reset_sessions() -> None:
    """Test/logout hook."""
    _sessions.clear()
    _credentials.clear()


async def start_device_authorization(start_url: str, region: str) -> DeviceAuthorization:
    """Register a throwaway public OAuth client and start the device
    authorization grant. The returned URL already carries the confirmation
    code, so opening it is a single "Confirm and allow" click."""
    import boto3

    def _start() -> DeviceAuthorization:
        client = boto3.client("sso-oidc", region_name=region)
        reg = client.register_client(clientName="harness-desktop", clientType="public")
        auth = client.start_device_authorization(
            clientId=reg["clientId"], clientSecret=reg["clientSecret"], startUrl=start_url
        )
        return DeviceAuthorization(
            verification_uri_complete=auth["verificationUriComplete"],
            user_code=auth["userCode"],
            device_code=auth["deviceCode"],
            client_id=reg["clientId"],
            client_secret=reg["clientSecret"],
            interval=auth.get("interval", 5),
            expires_in=auth.get("expiresIn", 600),
        )

    return await asyncio.to_thread(_start)


async def poll_for_token(auth: DeviceAuthorization, region: str, start_url: str) -> str:
    """Poll CreateToken until the user finishes confirming in the browser, or
    the device code expires. Returns and caches the SSO access token."""
    import boto3

    def _poll() -> str:
        client = boto3.client("sso-oidc", region_name=region)
        deadline = time.time() + auth.expires_in
        interval = auth.interval
        while time.time() < deadline:
            try:
                resp = client.create_token(
                    clientId=auth.client_id,
                    clientSecret=auth.client_secret,
                    grantType="urn:ietf:params:oauth:grant-type:device_code",
                    deviceCode=auth.device_code,
                )
                token = resp["accessToken"]
                _sessions[(start_url, region)] = _SsoSession(
                    access_token=token, expiry=time.time() + resp.get("expiresIn", 28_800)
                )
                return token
            except client.exceptions.AuthorizationPendingException:
                time.sleep(interval)
            except client.exceptions.SlowDownException:
                interval += 5
                time.sleep(interval)
        raise TimeoutError("AWS SSO sign-in timed out -- the code expired before it was confirmed")

    return await asyncio.to_thread(_poll)


async def sign_in(start_url: str, region: str, *, open_browser: bool = True) -> str:
    """Full interactive sign-in: start the device flow, open the confirmation
    URL, and wait for approval. Returns the SSO access token."""
    auth = await start_device_authorization(start_url, region)
    if open_browser:
        try:
            webbrowser.open(auth.verification_uri_complete)
        except Exception:  # noqa: BLE001, S110 -- the URL is still returned to the caller either way
            pass
    return await poll_for_token(auth, region, start_url)


def is_signed_in(start_url: str, region: str) -> bool:
    session = _sessions.get((start_url, region))
    return bool(session and time.time() < session.expiry)


def _require_session(start_url: str, region: str) -> _SsoSession:
    session = _sessions.get((start_url, region))
    if not session or time.time() >= session.expiry:
        raise RuntimeError("not signed in to AWS SSO -- call sign_in() first")
    return session


async def list_accounts(start_url: str, region: str) -> list[dict[str, str]]:
    import boto3

    session = _require_session(start_url, region)

    def _list() -> list[dict[str, str]]:
        client = boto3.client("sso", region_name=region)
        accounts = []
        for page in client.get_paginator("list_accounts").paginate(accessToken=session.access_token):
            accounts.extend(page.get("accountList", []))
        return [
            {"account_id": a["accountId"], "account_name": a.get("accountName", a["accountId"])}
            for a in accounts
        ]

    return await asyncio.to_thread(_list)


async def list_account_roles(start_url: str, region: str, account_id: str) -> list[str]:
    import boto3

    session = _require_session(start_url, region)

    def _list() -> list[str]:
        client = boto3.client("sso", region_name=region)
        roles = []
        for page in client.get_paginator("list_account_roles").paginate(
            accessToken=session.access_token, accountId=account_id
        ):
            roles.extend(r["roleName"] for r in page.get("roleList", []))
        return roles

    return await asyncio.to_thread(_list)


async def get_role_credentials(start_url: str, region: str, account_id: str, role_name: str) -> RoleCredentials:
    import boto3

    key = (start_url, region, account_id, role_name)
    cached = _credentials.get(key)
    if cached and not cached.expired:
        return cached

    session = _require_session(start_url, region)

    def _get() -> RoleCredentials:
        client = boto3.client("sso", region_name=region)
        resp = client.get_role_credentials(
            roleName=role_name, accountId=account_id, accessToken=session.access_token
        )["roleCredentials"]
        return RoleCredentials(
            access_key_id=resp["accessKeyId"],
            secret_access_key=resp["secretAccessKey"],
            session_token=resp["sessionToken"],
            expiration_ms=resp["expiration"],
        )

    creds = await asyncio.to_thread(_get)
    _credentials[key] = creds
    return creds
