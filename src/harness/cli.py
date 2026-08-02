"""Milestone 1 harness: same loop, same tools, any model."""

from __future__ import annotations

import asyncio

import typer
from rich.console import Console

from .ir import Message
from .models.gateway import Gateway
from .tools import builtin  # noqa: F401  (registers tools on import)
from .tools.registry import registry

app = typer.Typer(add_completion=False)
console = Console()

SYSTEM = (
    "You are a coding agent working in the current directory. "
    "Use tools to inspect and change files. Prefer graph queries over grep. "
    "Stop as soon as the task is done and say what you changed."
)


async def run(task: str, model: str, max_turns: int) -> None:
    gateway = Gateway()
    caps = gateway.resolve(model)
    strategy = gateway.strategy(caps)
    console.print(
        f"[dim]{caps.id} -> {strategy.name} "
        f"({caps.context_window:,} ctx, {'local' if caps.local else 'hosted'})[/dim]"
    )

    messages = [Message.text("user", task)]
    try:
        for turn in range(max_turns):
            result = await gateway.complete(
                model, messages, registry.specs(phase="act"), system=SYSTEM
            )
            messages.append(result.message)

            if text := result.message.flat_text():
                console.print(text)
            if not result.message.tool_calls:
                break

            results = []
            for call in result.message.tool_calls:
                flag = " [recovered]" if call.recovered else ""
                console.print(f"[cyan]-> {call.name}{flag}[/cyan] {call.arguments}")
                results.append(await registry.invoke(call.id, call.name, call.arguments))
            messages.append(Message.tool_results(results))
    finally:
        total = gateway.ledger.total
        cost = f" ${total.cost_usd:.4f}" if total.cost_usd else ""
        console.print(
            f"[dim]{total.input_tokens:,} in / {total.output_tokens:,} out{cost}[/dim]"
        )
        await gateway.aclose()


@app.command()
def main(
    task: str,
    model: str = typer.Option("plan", "--model", "-m", help="Role name or model id"),
    max_turns: int = typer.Option(12, "--max-turns"),
) -> None:
    asyncio.run(run(task, model, max_turns))


if __name__ == "__main__":
    app()
