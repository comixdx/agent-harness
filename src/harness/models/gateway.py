"""The gateway: the only object the runtime talks to.

Owns role bindings, adapter lifecycle, the tool-call shim, failover and the
usage ledger. Everything above this line is provider-blind.
"""

from __future__ import annotations

import asyncio
import tomllib
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..ir import Completion, Delta, Message, ToolSpec, Usage
from .base import AdapterError, LLMAdapter, collect
from .capabilities import DEFAULT_REGISTRY, ModelCaps, ModelRegistry
from .shim import ToolCallStrategy, select_strategy

_ADAPTERS: dict[str, str] = {
    "openai_compat": "harness.models.adapters.openai_compat:OpenAICompatAdapter",
    "anthropic": "harness.models.adapters.anthropic:AnthropicAdapter",
}


@dataclass
class Ledger:
    by_model: dict[str, Usage] = field(default_factory=dict)

    def record(self, model: str, usage: Usage) -> None:
        self.by_model[model] = self.by_model.get(model, Usage()) + usage

    @property
    def total(self) -> Usage:
        out = Usage()
        for usage in self.by_model.values():
            out = out + usage
        return out


def _load(path: str) -> type:
    module_name, _, attr = path.partition(":")
    module = __import__(module_name, fromlist=[attr])
    return getattr(module, attr)


class Gateway:
    def __init__(self, registry_path: Path | None = None) -> None:
        path = registry_path or DEFAULT_REGISTRY
        raw = tomllib.loads(path.read_text())
        self.registry = ModelRegistry.load(path)
        self.roles: dict[str, str] = raw.get("roles", {})
        self.fallbacks: dict[str, list[str]] = raw.get("fallback", {})
        self._adapters: dict[str, LLMAdapter] = {}
        self.ledger = Ledger()

    # -- resolution -------------------------------------------------------- #

    def resolve(self, role_or_model: str) -> ModelCaps:
        model_id = self.roles.get(role_or_model, role_or_model)
        return self.registry.get(model_id)

    def adapter(self, caps: ModelCaps) -> LLMAdapter:
        if caps.id not in self._adapters:
            cls = _load(_ADAPTERS[caps.provider])
            self._adapters[caps.id] = cls(caps)
        return self._adapters[caps.id]

    def strategy(self, caps: ModelCaps) -> ToolCallStrategy:
        return select_strategy(caps)

    # -- the one call the runtime makes ------------------------------------ #

    async def complete(
        self,
        role: str,
        messages: list[Message],
        tools: list[ToolSpec] | None = None,
        *,
        system: str | None = None,
        max_retries: int = 1,
        **kwargs: Any,
    ) -> Completion:
        chain = [self.resolve(role)]
        primary = chain[0].id
        chain += [self.registry.get(m) for m in self.fallbacks.get(primary, [])]

        last: Exception | None = None
        for caps in chain:
            strategy = self.strategy(caps)
            tools = tools or []
            call_kwargs = {**strategy.request_kwargs(tools), **kwargs}
            full_system = "\n\n".join(
                part for part in (system, strategy.system_suffix(tools)) if part
            )

            for attempt in range(max_retries + 1):
                try:
                    stream = self.adapter(caps).stream(
                        messages,
                        tools if caps.native_tools else None,
                        system=full_system or None,
                        **call_kwargs,
                    )
                    result = await collect(stream, model=caps.id, strategy=strategy.name)
                    result.message = strategy.parse(result.message)
                    self.ledger.record(caps.id, result.usage)

                    if result.message.tool_calls or result.message.flat_text():
                        return result
                    if attempt < max_retries:
                        nudge = strategy.repair(result.message, "empty response")
                        if nudge is None:
                            break
                        messages = [*messages, result.message, nudge]
                        continue
                    return result
                except AdapterError as exc:
                    last = exc
                    if not exc.retryable:
                        break
                    await asyncio.sleep(2**attempt)
        raise last or RuntimeError(f"no usable model for role {role!r}")

    async def stream(
        self, role: str, messages: list[Message], tools: list[ToolSpec] | None = None, **kw: Any
    ) -> AsyncIterator[Delta]:
        """Pass-through streaming for interactive use. No failover: once bytes
        are on the wire, switching models mid-render is worse than failing."""
        caps = self.resolve(role)
        strategy = self.strategy(caps)
        tools = tools or []
        system = "\n\n".join(
            p for p in (kw.pop("system", None), strategy.system_suffix(tools)) if p
        )
        async for delta in self.adapter(caps).stream(
            messages,
            tools if caps.native_tools else None,
            system=system or None,
            **{**strategy.request_kwargs(tools), **kw},
        ):
            yield delta

    async def aclose(self) -> None:
        await asyncio.gather(*(a.aclose() for a in self._adapters.values()))
