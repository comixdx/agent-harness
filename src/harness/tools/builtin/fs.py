"""Three tools, enough to prove the loop end to end."""

from __future__ import annotations

import asyncio
from pathlib import Path

from pydantic import BaseModel, Field

from ..registry import registry

WORKSPACE = Path.cwd()


def _resolve(rel: str) -> Path:
    path = (WORKSPACE / rel).resolve()
    if not path.is_relative_to(WORKSPACE.resolve()):
        raise ValueError(f"path escapes workspace: {rel}")
    return path


def prepare_path(rel: str) -> Path:
    path = _resolve(rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


class ReadArgs(BaseModel):
    path: str = Field(description="Path relative to the workspace root")
    max_lines: int = Field(default=400, description="Truncate after this many lines")


@registry.register("read_file", "Read a text file from the workspace", ReadArgs)
def read_file(args: ReadArgs) -> str:
    lines = _resolve(args.path).read_text().splitlines()
    body = "\n".join(f"{i:>5}\t{line}" for i, line in enumerate(lines[: args.max_lines], 1))
    if len(lines) > args.max_lines:
        body += f"\n... ({len(lines) - args.max_lines} more lines)"
    return body


class WriteArgs(BaseModel):
    path: str
    content: str


@registry.register("write_file", "Create or overwrite a file", WriteArgs, permission="write")
def write_file(args: WriteArgs) -> str:
    target = _resolve(args.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(args.content)
    problem = _verify(target)
    if problem:
        return (
            f"wrote {len(args.content)} bytes to {args.path}, but the file is INVALID: "
            f"{problem}. Rewrite it correctly."
        )
    return f"wrote {len(args.content)} bytes to {args.path}"


class BashArgs(BaseModel):
    command: str
    timeout: int = Field(default=120, le=600)


@registry.register("bash", "Run a shell command in the workspace", BashArgs, permission="exec")
async def bash(args: BashArgs) -> str:
    proc = await asyncio.create_subprocess_shell(
        args.command,
        cwd=WORKSPACE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=args.timeout)
    except TimeoutError:
        proc.kill()
        return f"timed out after {args.timeout}s"
    text = out.decode(errors="replace")[:20_000]
    return f"exit {proc.returncode}\n{text}"


def _verify(target: Path) -> str | None:
    """Parse what we just wrote. A small model producing well-formed JSON with
    broken content is the common failure -- constrained decoding cannot catch
    it, because the corruption is semantic. Returning the parse error as the
    tool result turns silent breakage into a self-correcting turn."""
    import ast
    import json

    suffix = target.suffix.lower()
    try:
        text = target.read_text()
    except OSError as exc:
        return f"unreadable: {exc}"

    try:
        if suffix == ".py":
            ast.parse(text)
        elif suffix == ".json":
            json.loads(text)
        elif suffix == ".toml":
            import tomllib

            tomllib.loads(text)
    except SyntaxError as exc:
        return f"{type(exc).__name__} line {exc.lineno}: {exc.msg}"
    except Exception as exc:  # noqa: BLE001 -- three unrelated parsers, any of
        # their exception types is a legitimate "file is broken" signal to
        # hand back to the model, not a bug to propagate.
        return f"{type(exc).__name__}: {exc}"
    return None
