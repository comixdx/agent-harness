"""Adapter protocol.

An adapter owns exactly one job: translate the IR to a provider's wire format
and stream the response back as Deltas. It must not make routing decisions, own
retries above the transport level, or know anything about the agent loop.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, Protocol

from ..ir import Completion, Delta, Message, TextBlock, ThinkingBlock, ToolSpec, Usage
from .capabilities import ModelCaps


class AdapterError(RuntimeError):
    """Transport or provider-side failure. `retryable` drives gateway failover."""

    def __init__(self, message: str, *, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


class LLMAdapter(Protocol):
    caps: ModelCaps

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolSpec] | None = None,
        *,
        system: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[Delta]: ...

    async def describe(self) -> ModelCaps:
        """Ask the provider for its own metadata, when it exposes any."""
        ...

    async def aclose(self) -> None: ...


async def collect(stream: AsyncIterator[Delta], *, model: str, strategy: str) -> Completion:
    """Drain a Delta stream into a Completion. Used by non-streaming callers and
    by the eval replayer."""
    content: list[Any] = []
    text_buf: list[str] = []
    think_buf: list[str] = []
    usage = Usage()
    stop = "end_turn"

    def flush() -> None:
        if think_buf:
            content.append(ThinkingBlock(text="".join(think_buf)))
            think_buf.clear()
        if text_buf:
            content.append(TextBlock(text="".join(text_buf)))
            text_buf.clear()

    async for delta in stream:
        if delta.kind == "text" and delta.text:
            text_buf.append(delta.text)
        elif delta.kind == "thinking" and delta.text:
            think_buf.append(delta.text)
        elif delta.kind == "tool_call" and delta.tool_call:
            flush()
            content.append(delta.tool_call)
        elif delta.kind == "usage" and delta.usage:
            usage = usage + delta.usage
        elif delta.kind == "stop" and delta.stop_reason:
            stop = delta.stop_reason

    flush()
    return Completion(
        message=Message(role="assistant", content=content),
        stop_reason=stop,  # type: ignore[arg-type]
        usage=usage,
        model=model,
        strategy=strategy,
    )
