"""The canonical intermediate representation.

Every adapter translates provider wire formats to and from these types.
Nothing above `harness.models` should ever import a provider SDK type.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, Field

# --------------------------------------------------------------------------- #
# Content blocks
# --------------------------------------------------------------------------- #


class TextBlock(BaseModel):
    type: Literal["text"] = "text"
    text: str


class ThinkingBlock(BaseModel):
    """Reasoning output. `signature` is opaque and must be round-tripped verbatim
    when a provider requires thinking blocks to be echoed back."""

    type: Literal["thinking"] = "thinking"
    text: str
    signature: str | None = None
    redacted: bool = False


class ImageBlock(BaseModel):
    type: Literal["image"] = "image"
    media_type: str
    data: str  # base64


class ToolCallBlock(BaseModel):
    type: Literal["tool_call"] = "tool_call"
    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    # Set when the shim recovered this call from free text rather than a
    # structured field. Useful signal for the verifier and for eval triage.
    recovered: bool = False


class ToolResultBlock(BaseModel):
    type: Literal["tool_result"] = "tool_result"
    call_id: str
    content: str
    is_error: bool = False


ContentBlock = Annotated[
    Union[TextBlock, ThinkingBlock, ImageBlock, ToolCallBlock, ToolResultBlock],
    Field(discriminator="type"),
]


# --------------------------------------------------------------------------- #
# Messages
# --------------------------------------------------------------------------- #

Role = Literal["system", "user", "assistant", "tool"]


class Message(BaseModel):
    role: Role
    content: list[ContentBlock] = Field(default_factory=list)

    @classmethod
    def text(cls, role: Role, text: str) -> Message:
        return cls(role=role, content=[TextBlock(text=text)])

    @classmethod
    def tool_results(cls, results: list[ToolResultBlock]) -> Message:
        return cls(role="tool", content=list(results))

    @property
    def tool_calls(self) -> list[ToolCallBlock]:
        return [b for b in self.content if isinstance(b, ToolCallBlock)]

    def flat_text(self) -> str:
        return "".join(b.text for b in self.content if isinstance(b, TextBlock))


# --------------------------------------------------------------------------- #
# Tools
# --------------------------------------------------------------------------- #

Permission = Literal["read", "write", "exec", "net"]


class ToolSpec(BaseModel):
    """Provider-neutral tool description. `parameters` is a JSON Schema object,
    normally produced by `SomeModel.model_json_schema()`."""

    name: str
    description: str
    parameters: dict[str, Any]
    permission: Permission = "read"
    # Phases in which this tool is offered. The runtime subsets tools per phase
    # because small models degrade sharply past ~8 concurrent tools.
    phases: tuple[str, ...] = ("*",)


# --------------------------------------------------------------------------- #
# Results
# --------------------------------------------------------------------------- #

StopReason = Literal["end_turn", "tool_call", "max_tokens", "stop_sequence", "error"]


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float | None = None

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cache_read_tokens=self.cache_read_tokens + other.cache_read_tokens,
            cache_write_tokens=self.cache_write_tokens + other.cache_write_tokens,
            cost_usd=(self.cost_usd or 0.0) + (other.cost_usd or 0.0),
        )


class Delta(BaseModel):
    """One streaming increment. Adapters emit these; the runtime renders or
    accumulates them."""

    kind: Literal["text", "thinking", "tool_call", "usage", "stop"]
    text: str | None = None
    tool_call: ToolCallBlock | None = None
    usage: Usage | None = None
    stop_reason: StopReason | None = None


class Completion(BaseModel):
    message: Message
    stop_reason: StopReason
    usage: Usage
    model: str
    strategy: str  # which tool-call strategy produced this
