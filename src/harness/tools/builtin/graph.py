"""Graph-first retrieval tools, backed by graphify (see context/retrieval.py).

These give the model a way to ask about the codebase's shape -- what calls
what, how two concepts connect, what a symbol touches -- without reading files
one by one. The graph is built lazily on first use; no setup step required.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ...context.retrieval import GraphPort
from ..registry import registry
from .fs import WORKSPACE

_graph = GraphPort(WORKSPACE)


class QueryArgs(BaseModel):
    question: str = Field(description="Plain-language question about the codebase")
    budget: int = Field(default=2000, description="Approximate token budget for the answer")


@registry.register(
    "graph_query",
    "Ask a plain-language question about the codebase's structure "
    "(e.g. 'what connects auth to the database?'). Prefer this over grep/bash "
    "for 'how does X relate to Y' style questions.",
    QueryArgs,
    permission="write",  # may trigger a one-time local graph build
)
async def graph_query(args: QueryArgs) -> str:
    return await _graph.query(args.question, budget=args.budget)


class PathArgs(BaseModel):
    source: str = Field(description="Name of the starting symbol/file/concept")
    target: str = Field(description="Name of the destination symbol/file/concept")


@registry.register(
    "graph_path",
    "Trace the shortest connection path between two symbols, files, or concepts.",
    PathArgs,
    permission="write",
)
async def graph_path(args: PathArgs) -> str:
    return await _graph.path(args.source, args.target)


class ExplainArgs(BaseModel):
    node: str = Field(description="Name of the symbol, file, or concept to explain")


@registry.register(
    "graph_explain",
    "Explain one symbol/file/concept: where it's defined and everything it "
    "connects to (callers, callees, imports).",
    ExplainArgs,
    permission="write",
)
async def graph_explain(args: ExplainArgs) -> str:
    return await _graph.explain(args.node)


class RefreshArgs(BaseModel):
    force: bool = Field(
        default=False, description="Full re-scan instead of an incremental update"
    )


@registry.register(
    "graph_refresh",
    "Rebuild the codebase graph after making edits, so later graph_query/path/"
    "explain calls see the new code. Incremental by default.",
    RefreshArgs,
    permission="write",
)
async def graph_refresh(args: RefreshArgs) -> str:
    return await _graph.build(force=args.force)

