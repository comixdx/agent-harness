import pytest

from harness.models.adapters import aws_sso


class _AuthorizationPendingException(Exception):
    pass


class _SlowDownException(Exception):
    pass


class _FakeOidcExceptions:
    AuthorizationPendingException = _AuthorizationPendingException
    SlowDownException = _SlowDownException


class _FakeOidcClient:
    exceptions = _FakeOidcExceptions

    def __init__(self, poll_sequence):
        self._poll_sequence = list(poll_sequence)

    def register_client(self, clientName, clientType):
        return {"clientId": "cid", "clientSecret": "csecret"}

    def start_device_authorization(self, clientId, clientSecret, startUrl):
        return {
            "verificationUriComplete": "https://device.sso.us-east-1.amazonaws.com/?user_code=ABCD-EFGH",
            "userCode": "ABCD-EFGH",
            "deviceCode": "devcode123",
            "interval": 0,
            "expiresIn": 600,
        }

    def create_token(self, clientId, clientSecret, grantType, deviceCode):
        item = self._poll_sequence.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class _FakePaginator:
    def __init__(self, pages):
        self._pages = pages

    def paginate(self, **kwargs):
        return iter(self._pages)


class _FakeSsoClient:
    def __init__(self, accounts_pages=None, roles_pages=None, role_creds=None):
        self._accounts_pages = accounts_pages or []
        self._roles_pages = roles_pages or []
        self._role_creds = role_creds

    def get_paginator(self, name):
        if name == "list_accounts":
            return _FakePaginator(self._accounts_pages)
        if name == "list_account_roles":
            return _FakePaginator(self._roles_pages)
        raise ValueError(name)

    def get_role_credentials(self, roleName, accountId, accessToken):
        return {"roleCredentials": self._role_creds}


@pytest.fixture(autouse=True)
def _reset():
    aws_sso.reset_sessions()
    yield
    aws_sso.reset_sessions()


def _patch_boto3_client(monkeypatch, *, oidc=None, sso=None):
    def _fake_client(service_name, region_name=None, **kwargs):
        if service_name == "sso-oidc":
            return oidc
        if service_name == "sso":
            return sso
        raise ValueError(service_name)

    monkeypatch.setattr("boto3.client", _fake_client)


async def test_sign_in_polls_through_pending_then_succeeds(monkeypatch):
    oidc = _FakeOidcClient([_AuthorizationPendingException(), {"accessToken": "tok123", "expiresIn": 28_800}])
    _patch_boto3_client(monkeypatch, oidc=oidc)
    monkeypatch.setattr("webbrowser.open", lambda url: True)

    token = await aws_sso.sign_in("https://my-org.awsapps.com/start", "us-east-1")

    assert token == "tok123"
    assert aws_sso.is_signed_in("https://my-org.awsapps.com/start", "us-east-1")


async def test_sign_in_times_out_if_code_expires(monkeypatch):
    class _AlwaysPendingOidcClient(_FakeOidcClient):
        def create_token(self, clientId, clientSecret, grantType, deviceCode):
            raise _AuthorizationPendingException()

    oidc = _AlwaysPendingOidcClient([])
    _patch_boto3_client(monkeypatch, oidc=oidc)
    monkeypatch.setattr("webbrowser.open", lambda url: True)

    auth = await aws_sso.start_device_authorization("https://my-org.awsapps.com/start", "us-east-1")
    auth.expires_in = 0  # force immediate timeout without a slow test

    with pytest.raises(TimeoutError, match="timed out"):
        await aws_sso.poll_for_token(auth, "us-east-1", "https://my-org.awsapps.com/start")


async def test_list_accounts_requires_sign_in_first():
    with pytest.raises(RuntimeError, match="not signed in"):
        await aws_sso.list_accounts("https://my-org.awsapps.com/start", "us-east-1")


async def test_list_accounts_and_roles_after_sign_in(monkeypatch):
    oidc = _FakeOidcClient([{"accessToken": "tok123", "expiresIn": 28_800}])
    sso = _FakeSsoClient(
        accounts_pages=[{"accountList": [{"accountId": "111111111111", "accountName": "prod"}]}],
        roles_pages=[{"roleList": [{"roleName": "BedrockUser"}]}],
    )
    _patch_boto3_client(monkeypatch, oidc=oidc, sso=sso)
    monkeypatch.setattr("webbrowser.open", lambda url: True)

    await aws_sso.sign_in("https://my-org.awsapps.com/start", "us-east-1")
    accounts = await aws_sso.list_accounts("https://my-org.awsapps.com/start", "us-east-1")
    roles = await aws_sso.list_account_roles("https://my-org.awsapps.com/start", "us-east-1", "111111111111")

    assert accounts == [{"account_id": "111111111111", "account_name": "prod"}]
    assert roles == ["BedrockUser"]


async def test_get_role_credentials_caches_until_expired(monkeypatch):
    oidc = _FakeOidcClient([{"accessToken": "tok123", "expiresIn": 28_800}])
    call_count = 0

    class _CountingSsoClient(_FakeSsoClient):
        def get_role_credentials(self, roleName, accountId, accessToken):
            nonlocal call_count
            call_count += 1
            return super().get_role_credentials(roleName, accountId, accessToken)

    import time

    sso = _CountingSsoClient(role_creds={
        "accessKeyId": "AKIA...",
        "secretAccessKey": "secret",
        "sessionToken": "token",
        "expiration": int((time.time() + 3600) * 1000),
    })
    _patch_boto3_client(monkeypatch, oidc=oidc, sso=sso)
    monkeypatch.setattr("webbrowser.open", lambda url: True)

    await aws_sso.sign_in("https://my-org.awsapps.com/start", "us-east-1")
    creds1 = await aws_sso.get_role_credentials("https://my-org.awsapps.com/start", "us-east-1", "111", "Role")
    creds2 = await aws_sso.get_role_credentials("https://my-org.awsapps.com/start", "us-east-1", "111", "Role")

    assert creds1 is creds2
    assert call_count == 1
