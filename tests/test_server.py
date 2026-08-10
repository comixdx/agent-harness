from pydantic import BaseModel

from harness.ir import Delta, Message, Usage
from harness.models.gateway import Gateway
from harness.runtime.server import Session
from harness.tools.registry import registry


class EchoArgs(BaseModel):
    value: str


registry.register("echo", "echo back a value", EchoArgs)(lambda args: f"echo: {args.value}")


async def test_text_only_turn_emits_deltas_then_usage_then_done():
    gateway = Gateway()

    async def fake_stream(role, messages, tools=None, **kw):
        yield Delta(kind="text", text="Hello")
        yield Delta(kind="text", text=" world")
        yield Delta(kind="usage", usage=Usage(input_tokens=5, output_tokens=2))
        yield Delta(kind="stop", stop_reason="end_turn")

    gateway.stream = fake_stream
    session = Session(gateway=gateway)

    events = [e async for e in session.run_turn("hi", "triage")]

    assert events == [
        {"type": "text_delta", "text": "Hello"},
        {"type": "text_delta", "text": " world"},
        {"type": "usage", "input_tokens": 5, "output_tokens": 2, "cost_usd": None},
        {"type": "turn_done"},
    ]
    assert len(session.messages) == 2
    assert session.messages[0].role == "user"
    assert session.messages[1].flat_text() == "Hello world"


async def test_unexpected_mid_stream_exception_surfaces_as_error_not_a_crash():
    """Regression test: a NotImplementedError from an incomplete shim (e.g.
    the GBNF grammar converter hitting a schema shape it doesn't support yet)
    used to propagate straight out of run_turn, killing the WS connection
    instead of reaching the client as an error event."""
    gateway = Gateway()

    async def fake_stream(role, messages, tools=None, **kw):
        raise NotImplementedError("json_schema_to_gbnf: implement object/string/enum subset")
        yield  # pragma: no cover -- makes this an async generator

    gateway.stream = fake_stream
    session = Session(gateway=gateway)

    events = [e async for e in session.run_turn("hi", "triage")]

    assert events == [
        {
            "type": "error",
            "message": "NotImplementedError: json_schema_to_gbnf: implement object/string/enum subset",
        }
    ]


async def test_tool_call_is_invoked_and_loop_continues():
    gateway = Gateway()
    call_count = 0

    async def fake_stream(role, messages, tools=None, **kw):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            yield Delta(
                kind="tool_call",
                tool_call=__import__("harness.ir", fromlist=["ToolCallBlock"]).ToolCallBlock(
                    id="c1", name="echo", arguments={"value": "hi"}
                ),
            )
            yield Delta(kind="stop", stop_reason="tool_call")
        else:
            yield Delta(kind="text", text="done")
            yield Delta(kind="stop", stop_reason="end_turn")

    gateway.stream = fake_stream
    session = Session(gateway=gateway)

    events = [e async for e in session.run_turn("hi", "triage")]

    tool_call_events = [e for e in events if e["type"] == "tool_call"]
    tool_result_events = [e for e in events if e["type"] == "tool_result"]
    assert tool_call_events == [
        {"id": "c1", "name": "echo", "arguments": {"value": "hi"}, "recovered": False, "type": "tool_call"}
    ]
    assert tool_result_events == [
        {"type": "tool_result", "call_id": "c1", "content": "echo: hi", "is_error": False}
    ]
    assert events[-1] == {"type": "turn_done"}
    assert call_count == 2


async def test_hello_lists_roles_and_models():
    session = Session(gateway=Gateway())
    reply = session.hello()
    assert reply["type"] == "ready"
    assert reply["roles"]["plan"] == "anthropic/opus-5"
    assert "anthropic/opus-5" in reply["models"]


async def test_hello_reports_api_key_env_so_the_ui_knows_what_to_ask_for():
    session = Session(gateway=Gateway())
    reply = session.hello()
    assert reply["models"]["anthropic/opus-5"]["api_key_env"] == "ANTHROPIC_API_KEY"
    assert reply["models"]["local/qwen3-8b"]["api_key_env"] is None


async def test_reset_clears_conversation_history():
    session = Session(gateway=Gateway())
    session.messages.append(Message.text("user", "hi"))
    session.messages.append(Message.text("assistant", "hello"))

    events = [e async for e in session.handle_client_message({"type": "reset"})]

    assert events == [{"type": "reset_ok"}]
    assert session.messages == []


async def test_unknown_message_type_surfaces_as_error_event():
    session = Session(gateway=Gateway())
    events = [e async for e in session.handle_client_message({"type": "bogus"})]
    assert events == [{"type": "error", "message": "unknown message type 'bogus'"}]


async def test_add_model_registers_and_echoes_ready(tmp_path):
    session = Session(gateway=Gateway(user_models_path=tmp_path / "models.local.toml"))

    events = [
        e
        async for e in session.handle_client_message(
            {
                "type": "add_model",
                "id": "local/my-llama",
                "provider": "openai_compat",
                "model": "llama3.1:8b",
                "base_url": "http://localhost:11434/v1",
                "native_tools": True,
            }
        )
    ]

    assert len(events) == 1
    assert events[0]["type"] == "ready"
    assert "local/my-llama" in events[0]["models"]
    assert session.gateway.resolve("local/my-llama").model == "llama3.1:8b"


async def test_add_model_with_missing_fields_surfaces_as_error_event():
    session = Session(gateway=Gateway())
    events = [e async for e in session.handle_client_message({"type": "add_model", "id": "local/x"})]
    assert len(events) == 1
    assert events[0]["type"] == "error"


async def test_azure_login_success_surfaces_account(monkeypatch):
    from harness.models.adapters import azure_openai

    async def fake_sign_in():
        return "alex@example.com"

    monkeypatch.setattr(azure_openai, "sign_in", fake_sign_in)
    session = Session(gateway=Gateway())

    events = [e async for e in session.handle_client_message({"type": "azure_login"})]

    assert events == [{"type": "azure_login_ok", "account": "alex@example.com"}]


async def test_azure_login_failure_surfaces_as_error_event(monkeypatch):
    from harness.models.adapters import azure_openai

    async def fake_sign_in():
        raise RuntimeError("user declined consent")

    monkeypatch.setattr(azure_openai, "sign_in", fake_sign_in)
    session = Session(gateway=Gateway())

    events = [e async for e in session.handle_client_message({"type": "azure_login"})]

    assert len(events) == 1
    assert events[0]["type"] == "error"
    assert "user declined consent" in events[0]["message"]


async def test_azure_list_deployments_returns_deployment_names(monkeypatch):
    from harness.models.adapters import azure_openai

    async def fake_list_deployments(endpoint, api_version):
        assert endpoint == "https://my-resource.openai.azure.com"
        return ["gpt-4o", "gpt-4o-mini"]

    monkeypatch.setattr(azure_openai, "list_deployments", fake_list_deployments)
    session = Session(gateway=Gateway())

    events = [
        e
        async for e in session.handle_client_message(
            {"type": "azure_list_deployments", "endpoint": "https://my-resource.openai.azure.com"}
        )
    ]

    assert events == [{"type": "azure_deployments", "deployments": ["gpt-4o", "gpt-4o-mini"]}]


async def test_azure_list_deployments_failure_surfaces_as_error_event(monkeypatch):
    from harness.models.adapters import azure_openai

    async def fake_list_deployments(endpoint, api_version):
        raise RuntimeError("not signed in to Azure -- call sign_in() first")

    monkeypatch.setattr(azure_openai, "list_deployments", fake_list_deployments)
    session = Session(gateway=Gateway())

    events = [
        e
        async for e in session.handle_client_message(
            {"type": "azure_list_deployments", "endpoint": "https://my-resource.openai.azure.com"}
        )
    ]

    assert len(events) == 1
    assert events[0]["type"] == "error"


async def test_aws_sso_login_emits_verification_then_ok(monkeypatch):
    from harness.models.adapters import aws_sso

    class _Auth:
        verification_uri_complete = "https://device.sso.us-east-1.amazonaws.com/?user_code=ABCD-EFGH"
        user_code = "ABCD-EFGH"

    async def fake_start(start_url, region):
        assert start_url == "https://my-org.awsapps.com/start"
        assert region == "us-east-1"
        return _Auth()

    async def fake_poll(auth, region, start_url):
        return "sso-token"

    monkeypatch.setattr(aws_sso, "start_device_authorization", fake_start)
    monkeypatch.setattr(aws_sso, "poll_for_token", fake_poll)
    monkeypatch.setattr("webbrowser.open", lambda url: True)
    session = Session(gateway=Gateway())

    events = [
        e
        async for e in session.handle_client_message(
            {"type": "aws_sso_login", "start_url": "https://my-org.awsapps.com/start", "region": "us-east-1"}
        )
    ]

    assert events == [
        {
            "type": "aws_sso_verification",
            "verification_uri": "https://device.sso.us-east-1.amazonaws.com/?user_code=ABCD-EFGH",
            "user_code": "ABCD-EFGH",
        },
        {"type": "aws_sso_login_ok"},
    ]


async def test_aws_sso_login_poll_failure_surfaces_as_error_after_verification(monkeypatch):
    from harness.models.adapters import aws_sso

    class _Auth:
        verification_uri_complete = "https://device.sso.us-east-1.amazonaws.com/?user_code=ABCD-EFGH"
        user_code = "ABCD-EFGH"

    async def fake_start(start_url, region):
        return _Auth()

    async def fake_poll(auth, region, start_url):
        raise TimeoutError("AWS SSO sign-in timed out")

    monkeypatch.setattr(aws_sso, "start_device_authorization", fake_start)
    monkeypatch.setattr(aws_sso, "poll_for_token", fake_poll)
    monkeypatch.setattr("webbrowser.open", lambda url: True)
    session = Session(gateway=Gateway())

    events = [
        e
        async for e in session.handle_client_message(
            {"type": "aws_sso_login", "start_url": "https://my-org.awsapps.com/start", "region": "us-east-1"}
        )
    ]

    assert events[0]["type"] == "aws_sso_verification"
    assert events[1]["type"] == "error"


async def test_aws_list_accounts_and_roles(monkeypatch):
    from harness.models.adapters import aws_sso

    async def fake_list_accounts(start_url, region):
        return [{"account_id": "111111111111", "account_name": "prod"}]

    async def fake_list_roles(start_url, region, account_id):
        assert account_id == "111111111111"
        return ["BedrockUser"]

    monkeypatch.setattr(aws_sso, "list_accounts", fake_list_accounts)
    monkeypatch.setattr(aws_sso, "list_account_roles", fake_list_roles)
    session = Session(gateway=Gateway())

    accounts_events = [
        e
        async for e in session.handle_client_message(
            {"type": "aws_list_accounts", "start_url": "https://my-org.awsapps.com/start", "region": "us-east-1"}
        )
    ]
    roles_events = [
        e
        async for e in session.handle_client_message(
            {
                "type": "aws_list_roles",
                "start_url": "https://my-org.awsapps.com/start",
                "region": "us-east-1",
                "account_id": "111111111111",
            }
        )
    ]

    assert accounts_events == [{"type": "aws_accounts", "accounts": [{"account_id": "111111111111", "account_name": "prod"}]}]
    assert roles_events == [{"type": "aws_roles", "roles": ["BedrockUser"]}]


async def test_aws_list_models_with_sso_credentials(monkeypatch):
    from harness.models.adapters import aws_sso, bedrock

    class _Creds:
        access_key_id = "AKIA..."
        secret_access_key = "secret"
        session_token = "token"

    async def fake_get_role_credentials(start_url, region, account_id, role_name):
        assert (start_url, region, account_id, role_name) == (
            "https://my-org.awsapps.com/start",
            "us-east-1",
            "111111111111",
            "BedrockUser",
        )
        return _Creds()

    async def fake_list_foundation_models(region, creds):
        assert region == "us-east-1"
        assert creds is not None
        return [{"model_id": "anthropic.claude-3-5-sonnet-20241022-v2:0", "model_name": "Claude 3.5 Sonnet"}]

    monkeypatch.setattr(aws_sso, "get_role_credentials", fake_get_role_credentials)
    monkeypatch.setattr(bedrock, "list_foundation_models", fake_list_foundation_models)
    session = Session(gateway=Gateway())

    events = [
        e
        async for e in session.handle_client_message(
            {
                "type": "aws_list_models",
                "region": "us-east-1",
                "start_url": "https://my-org.awsapps.com/start",
                "account_id": "111111111111",
                "role_name": "BedrockUser",
            }
        )
    ]

    assert events == [
        {"type": "aws_models", "models": [{"model_id": "anthropic.claude-3-5-sonnet-20241022-v2:0", "model_name": "Claude 3.5 Sonnet"}]}
    ]


async def test_aws_list_models_without_sso_uses_default_credential_chain(monkeypatch):
    from harness.models.adapters import bedrock

    async def fake_list_foundation_models(region, creds):
        assert creds is None
        return []

    monkeypatch.setattr(bedrock, "list_foundation_models", fake_list_foundation_models)
    session = Session(gateway=Gateway())

    events = [
        e async for e in session.handle_client_message({"type": "aws_list_models", "region": "us-east-1"})
    ]

    assert events == [{"type": "aws_models", "models": []}]
