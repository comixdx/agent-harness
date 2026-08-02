"""GraphPort: a graph-backed alternative to grepping the workspace file by file.

Wraps the `graphify` CLI (https://github.com/Graphify-Labs/graphify), which
parses the codebase locally with tree-sitter -- no LLM, no network -- into a
queryable knowledge graph (`graphify-out/graph.json`), then answers
`query`/`path`/`explain` questions against it in a token-budgeted, LLM-ready
text format.

We shell out to the installed CLI rather than importing graphify's Python
internals: the CLI's text output is the documented, stable contract; its
internal modules are not. This mirrors how `models/adapters` never imports a
provider SDK's private types -- only the documented wire surface.
"""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

_GRAPH_DIR = "graphify-out"
_GRAPH_FILE = "graph.json"

INSTALL_HINT = (
    "graphify is not on PATH. Install it with `uv tool install graphifyy` "
    "(see https://github.com/Graphify-Labs/graphify), then retry."
)


class GraphUnavailable(RuntimeError):
    """graphify is missing, failed to run, or the workspace has no graph."""


class GraphPort:
    """One instance per workspace root. Builds the graph lazily on first use
    (`--code-only`: local AST pass, no API key needed) and re-extracts
    incrementally on `refresh()`."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self._build_lock = asyncio.Lock()

    @property
    def graph_path(self) -> Path:
        return self.workspace / _GRAPH_DIR / _GRAPH_FILE

    async def _run(self, *args: str) -> str:
        binary = shutil.which("graphify")
        if binary is None:
            raise GraphUnavailable(INSTALL_HINT)
        proc = await asyncio.create_subprocess_exec(
            binary,
            *args,
            cwd=self.workspace,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await proc.communicate()
        if proc.returncode != 0:
            detail = (err or out).decode(errors="replace").strip()
            raise GraphUnavailable(detail or f"graphify exited {proc.returncode}")
        return out.decode(errors="replace").strip()

    async def build(self, *, force: bool = False) -> str:
        """Local, LLM-free extraction. Incremental (only changed files) when a
        graph already exists, unless `force` clears the incremental gate."""
        args = ["extract", ".", "--code-only"]
        if force:
            args.append("--force")
        return await self._run(*args)

    async def ensure_graph(self) -> None:
        if not self.graph_path.exists():
            async with self._build_lock:
                if not self.graph_path.exists():
                    await self.build()

    async def query(self, question: str, *, budget: int = 2000) -> str:
        await self.ensure_graph()
        return await self._run(
            "query", question, "--budget", str(budget), "--graph", str(self.graph_path)
        )

    async def path(self, source: str, target: str) -> str:
        await self.ensure_graph()
        return await self._run("path", source, target, "--graph", str(self.graph_path))

    async def explain(self, node: str) -> str:
        await self.ensure_graph()
        return await self._run("explain", node, "--graph", str(self.graph_path))

