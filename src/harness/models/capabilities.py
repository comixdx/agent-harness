"""Capability descriptors.

The runtime branches on `ModelCaps`, never on provider identity. If you ever
write `if provider == "ollama"` outside this package, the boundary has failed.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

GrammarKind = Literal["gbnf", "guided_json", "ollama_format", "outlines"]

DEFAULT_REGISTRY = Path(__file__).with_name("models.toml")


class ModelCaps(BaseModel):
    """Everything the runtime needs to know about a model.

    Numbers here are configuration, not truth. Verify against the provider's own
    metadata endpoint before trusting them in production -- see `refresh()`.
    """

    id: str  # harness-side name, e.g. "local/qwen3-8b"
    provider: Literal["openai_compat", "anthropic", "gemini", "bedrock", "azure_openai"]
    model: str  # the string the provider expects on the wire
    base_url: str | None = None
    api_key_env: str | None = None

    context_window: int = 8_192
    max_output: int = 4_096

    native_tools: bool = False
    structured_output: bool = False
    grammar: GrammarKind | None = None
    parallel_tool_calls: bool = False
    vision: bool = False
    thinking: bool = False

    input_cost_per_mtok: float | None = None
    output_cost_per_mtok: float | None = None

    # Tokenizer hint: tiktoken encoding name, HF repo id, or None -> heuristic.
    tokenizer: str | None = None

    extra: dict[str, str | int | float | bool] = Field(default_factory=dict)

    @property
    def local(self) -> bool:
        # A model is local if it needs no credential. Keying off price would
        # mislabel any hosted model whose pricing simply hasn't been filled in.
        # Cloud-identity providers authenticate via a signed-in session rather
        # than an api_key_env var, so they're never "local" even though that
        # field is unset for them.
        if self.provider in ("azure_openai", "bedrock"):
            return False
        return self.api_key_env is None

    def cost(self, input_tokens: int, output_tokens: int) -> float | None:
        if self.input_cost_per_mtok is None or self.output_cost_per_mtok is None:
            return None
        return (
            input_tokens * self.input_cost_per_mtok
            + output_tokens * self.output_cost_per_mtok
        ) / 1_000_000


class ModelRegistry(BaseModel):
    models: dict[str, ModelCaps] = Field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | None = None) -> ModelRegistry:
        path = path or DEFAULT_REGISTRY
        raw = tomllib.loads(path.read_text())
        models = {
            key: ModelCaps(id=key, **body) for key, body in raw.get("model", {}).items()
        }
        return cls(models=models)

    def register(self, caps: ModelCaps) -> None:
        """Add or replace a model at runtime (e.g. a user-registered Ollama model)."""
        self.models[caps.id] = caps

    def get(self, model_id: str) -> ModelCaps:
        try:
            return self.models[model_id]
        except KeyError:
            known = ", ".join(sorted(self.models)) or "<empty registry>"
            raise KeyError(f"unknown model {model_id!r}; registered: {known}") from None

    async def refresh(self, model_id: str) -> ModelCaps:
        """Overwrite static config with provider-reported metadata where the
        provider exposes it.

        Anthropic's Models API returns `max_input_tokens`, `max_tokens` and a
        `capabilities` object per model; OpenAI-compatible servers expose
        `GET /v1/models`, though local servers usually report very little.
        Treat a failure here as non-fatal and fall back to the TOML values.
        """
        raise NotImplementedError("wire up in models/adapters/*.describe()")
