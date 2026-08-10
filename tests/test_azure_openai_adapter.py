import httpx
import pytest
import respx

from harness.models.adapters import azure_openai
from harness.models.adapters.azure_openai import AzureOpenAIAdapter, _EntraBearerAuth
from harness.models.capabilities import ModelCaps


class _FakeAuthRecord:
    def __init__(self, username: str) -> None:
        self.username = username


class _FakeCredential:
    def __init__(self, username: str = "alex@example.com") -> None:
        self.username = username
        self.authenticate_calls: list[tuple] = []

    def authenticate(self, *, scopes):
        self.authenticate_calls.append(tuple(scopes))
        return _FakeAuthRecord(self.username)


@pytest.fixture(autouse=True)
def _reset_credential():
    azure_openai.reset_credential()
    yield
    azure_openai.reset_credential()


def _caps(**overrides) -> ModelCaps:
    fields = {
        "id": "azure/gpt4o",
        "provider": "azure_openai",
        "model": "gpt-4o",
        "base_url": "https://my-resource.openai.azure.com",
        "context_window": 128_000,
        "native_tools": True,
        **overrides,
    }
    return ModelCaps(**fields)


async def test_sign_in_returns_username_and_caches_credential(monkeypatch):
    fake = _FakeCredential("alex@example.com")
    monkeypatch.setattr(azure_openai, "_get_credential", lambda: fake)

    username = await azure_openai.sign_in()

    assert username == "alex@example.com"
    assert fake.authenticate_calls == [(azure_openai._SCOPE,)]


async def test_list_deployments_requires_sign_in_first():
    with pytest.raises(RuntimeError, match="not signed in"):
        await azure_openai.list_deployments("https://my-resource.openai.azure.com")


async def test_list_deployments_parses_ids(monkeypatch):
    azure_openai._credential = _FakeCredential()
    monkeypatch.setattr(
        "azure.identity.get_bearer_token_provider",
        lambda credential, scope: (lambda: "fake-token"),
    )

    with respx.mock:
        respx.get(
            "https://my-resource.openai.azure.com/openai/deployments",
            params={"api-version": azure_openai.DEFAULT_API_VERSION},
        ).mock(
            return_value=httpx.Response(
                200, json={"data": [{"id": "gpt-4o"}, {"id": "gpt-4o-mini"}]}
            )
        )
        deployments = await azure_openai.list_deployments("https://my-resource.openai.azure.com")

    assert deployments == ["gpt-4o", "gpt-4o-mini"]


async def test_entra_bearer_auth_sets_header_from_token_provider():
    auth = _EntraBearerAuth(lambda: "sk-fake-entra-token")
    request = httpx.Request("GET", "https://example.com")

    flow = auth.async_auth_flow(request)
    signed_request = await flow.__anext__()

    assert signed_request.headers["Authorization"] == "Bearer sk-fake-entra-token"


async def test_adapter_builds_deployment_scoped_base_url(monkeypatch):
    monkeypatch.setattr(azure_openai, "_get_credential", lambda: _FakeCredential())
    monkeypatch.setattr(
        "azure.identity.get_bearer_token_provider",
        lambda credential, scope: (lambda: "fake-token"),
    )

    caps = _caps(extra={"deployment": "my-gpt4o-deployment", "api_version": "2024-08-01-preview"})
    adapter = AzureOpenAIAdapter(caps)

    assert str(adapter._client.base_url) == "https://my-resource.openai.azure.com/openai/deployments/my-gpt4o-deployment/"
    assert adapter._client.params["api-version"] == "2024-08-01-preview"
    await adapter.aclose()


async def test_adapter_defaults_deployment_to_model_name_and_default_api_version(monkeypatch):
    monkeypatch.setattr(azure_openai, "_get_credential", lambda: _FakeCredential())
    monkeypatch.setattr(
        "azure.identity.get_bearer_token_provider",
        lambda credential, scope: (lambda: "fake-token"),
    )

    adapter = AzureOpenAIAdapter(_caps())

    assert str(adapter._client.base_url) == "https://my-resource.openai.azure.com/openai/deployments/gpt-4o/"
    assert adapter._client.params["api-version"] == azure_openai.DEFAULT_API_VERSION
    await adapter.aclose()


async def test_adapter_streams_chat_completions_through_inherited_openai_wire_format(monkeypatch):
    monkeypatch.setattr(azure_openai, "_get_credential", lambda: _FakeCredential())
    monkeypatch.setattr(
        "azure.identity.get_bearer_token_provider",
        lambda credential, scope: (lambda: "fake-token"),
    )

    sse_body = (
        b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
        b'data: {"choices":[{"delta":{},"finish_reason":"stop"}],'
        b'"usage":{"prompt_tokens":3,"completion_tokens":1}}\n\n'
        b"data: [DONE]\n\n"
    )

    with respx.mock:
        route = respx.post(
            "https://my-resource.openai.azure.com/openai/deployments/gpt-4o/chat/completions",
        ).mock(return_value=httpx.Response(200, content=sse_body, headers={"content-type": "text/event-stream"}))

        adapter = AzureOpenAIAdapter(_caps())
        from harness.ir import Message

        deltas = [d async for d in adapter.stream([Message.text("user", "hi")])]
        await adapter.aclose()

    assert route.called
    assert route.calls.last.request.url.params["api-version"] == azure_openai.DEFAULT_API_VERSION
    assert route.calls.last.request.headers["authorization"] == "Bearer fake-token"
    kinds = [d.kind for d in deltas]
    assert "text" in kinds
    assert "usage" in kinds
    assert "stop" in kinds
