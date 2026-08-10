from harness.models.capabilities import ModelCaps
from harness.models.gateway import Gateway


def _ollama_caps(model_id: str = "local/my-llama") -> ModelCaps:
    return ModelCaps(
        id=model_id,
        provider="openai_compat",
        model="llama3.1:8b",
        base_url="http://localhost:11434/v1",
        context_window=32768,
        native_tools=True,
    )


def test_add_model_is_immediately_resolvable(tmp_path):
    gateway = Gateway(user_models_path=tmp_path / "models.local.toml")
    gateway.add_model(_ollama_caps())

    caps = gateway.resolve("local/my-llama")
    assert caps.model == "llama3.1:8b"
    assert caps.base_url == "http://localhost:11434/v1"


def test_add_model_persists_across_gateway_instances(tmp_path):
    user_models_path = tmp_path / "models.local.toml"
    gateway = Gateway(user_models_path=user_models_path)
    gateway.add_model(_ollama_caps())

    assert user_models_path.exists()

    reloaded = Gateway(user_models_path=user_models_path)
    caps = reloaded.resolve("local/my-llama")
    assert caps.model == "llama3.1:8b"
    assert caps.native_tools is True


def test_add_model_does_not_touch_the_packaged_registry(tmp_path):
    from harness.models.capabilities import DEFAULT_REGISTRY

    before = DEFAULT_REGISTRY.read_text()
    gateway = Gateway(user_models_path=tmp_path / "models.local.toml")
    gateway.add_model(_ollama_caps())

    assert DEFAULT_REGISTRY.read_text() == before
    assert "local/my-llama" not in before
