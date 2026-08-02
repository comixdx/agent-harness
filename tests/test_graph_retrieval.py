import asyncio

import pytest

from harness.context.retrieval import GraphPort, GraphUnavailable


class _FakeProc:
    def __init__(self, out: bytes, err: bytes, returncode: int) -> None:
        self._out = out
        self._err = err
        self.returncode = returncode

    async def communicate(self) -> tuple[bytes, bytes]:
        return self._out, self._err


def test_run_raises_when_graphify_not_on_path(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    port = GraphPort(tmp_path)
    with pytest.raises(GraphUnavailable, match="not on PATH"):
        asyncio.run(port._run("query", "anything"))


def test_query_builds_graph_lazily_then_queries(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/graphify")
    calls: list[list[str]] = []

    async def fake_exec(binary, *args, **kwargs):
        calls.append(list(args))
        if args[0] == "extract":
            (tmp_path / "graphify-out").mkdir(exist_ok=True)
            (tmp_path / "graphify-out" / "graph.json").write_text("{}")
            return _FakeProc(b"built", b"", 0)
        return _FakeProc(b"the answer", b"", 0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    port = GraphPort(tmp_path)
    result = asyncio.run(port.query("what connects a to b?"))

    assert result == "the answer"
    assert calls[0][:3] == ["extract", ".", "--code-only"]
    assert calls[1][0] == "query"


def test_ensure_graph_skips_build_when_graph_present(tmp_path, monkeypatch):
    (tmp_path / "graphify-out").mkdir()
    (tmp_path / "graphify-out" / "graph.json").write_text("{}")
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/graphify")

    async def fake_exec(binary, *args, **kwargs):
        raise AssertionError("should not build: graph already exists")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    port = GraphPort(tmp_path)
    asyncio.run(port.ensure_graph())


def test_nonzero_exit_raises_graph_unavailable(tmp_path, monkeypatch):
    (tmp_path / "graphify-out").mkdir()
    (tmp_path / "graphify-out" / "graph.json").write_text("{}")
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/graphify")

    async def fake_exec(binary, *args, **kwargs):
        return _FakeProc(b"", b"error: graph file must be a .json file", 1)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    port = GraphPort(tmp_path)
    with pytest.raises(GraphUnavailable, match="must be a .json file"):
        asyncio.run(port.explain("Foo"))
