"""Tool registry.

Define a tool once as a pydantic model; get JSON Schema for free, which feeds
every rung of the shim ladder (native tools array, guided_json, GBNF, and the
text manual). Permission classes drive the approval gate.
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel

from ..ir import Permission, ToolResultBlock, ToolSpec

ArgsT = TypeVar("ArgsT", bound=BaseModel)
Handler = Callable[[Any], Awaitable[str] | str]


@dataclass
class RegisteredTool:
    spec: ToolSpec
    args_model: type[BaseModel]
    handler: Handler

    async def invoke(self, call_id: str, arguments: dict[str, Any]) -> ToolResultBlock:
        # Both catches are deliberately unbounded: a handler is arbitrary user
        # code, so any exception it raises must become a tool_result the model
        # can react to, not a crash of the agent loop.
        try:
            args = self.args_model.model_validate(arguments)
        except Exception as exc:  # noqa: BLE001
            return ToolResultBlock(
                call_id=call_id, content=f"invalid arguments: {exc}", is_error=True
            )
        try:
            result = self.handler(args)
            if inspect.isawaitable(result):
                result = await result
            return ToolResultBlock(call_id=call_id, content=str(result))
        except Exception as exc:  # noqa: BLE001
            return ToolResultBlock(call_id=call_id, content=f"{type(exc).__name__}: {exc}", is_error=True)


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(
        self,
        name: str,
        description: str,
        args_model: type[BaseModel],
        *,
        permission: Permission = "read",
        phases: tuple[str, ...] = ("*",),
    ) -> Callable[[Handler], Handler]:
        def decorator(handler: Handler) -> Handler:
            schema = args_model.model_json_schema()
            schema.pop("title", None)
            self._tools[name] = RegisteredTool(
                spec=ToolSpec(
                    name=name,
                    description=description,
                    parameters=schema,
                    permission=permission,
                    phases=phases,
                ),
                args_model=args_model,
                handler=handler,
            )
            return handler

        return decorator

    def specs(self, phase: str = "*") -> list[ToolSpec]:
        """Subset by phase. Small models degrade sharply past ~8 tools, so the
        loop asks for only what the current phase needs."""
        return [
            t.spec
            for t in self._tools.values()
            if phase == "*" or "*" in t.spec.phases or phase in t.spec.phases
        ]

    def get(self, name: str) -> RegisteredTool | None:
        return self._tools.get(name)

    async def invoke(self, call_id: str, name: str, arguments: dict[str, Any]) -> ToolResultBlock:
        tool = self.get(name)
        if tool is None:
            known = ", ".join(sorted(self._tools))
            return ToolResultBlock(
                call_id=call_id,
                content=f"no such tool {name!r}. Available: {known}",
                is_error=True,
            )
        return await tool.invoke(call_id, arguments)


registry = ToolRegistry()
