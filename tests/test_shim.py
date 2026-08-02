from harness.ir import Message
from harness.models.capabilities import ModelCaps
from harness.models.shim import ReActStrategy, StructuredStrategy, select_strategy


def caps(**kw) -> ModelCaps:
    return ModelCaps(id="t", provider="openai_compat", model="t", **kw)


def test_ladder_order():
    assert select_strategy(caps(native_tools=True)).name == "native"
    assert select_strategy(caps(grammar="gbnf")).name == "grammar:gbnf"
    assert select_strategy(caps(structured_output=True)).name == "structured"
    assert select_strategy(caps()).name == "react"


def test_react_parses_fenced_and_trailing_prose():
    raw = 'Thought: look\nAction: read_file\nAction Input: {"path": "a.py"}\nObservation:'
    parsed = ReActStrategy().parse(Message.text("assistant", raw))
    call = parsed.tool_calls[0]
    assert (call.name, call.arguments["path"], call.recovered) == ("read_file", "a.py", True)


def test_structured_recovers_from_surrounding_text():
    raw = 'Sure!\n```json\n{"tool": "bash", "arguments": {"command": "ls"}}\n```'
    parsed = StructuredStrategy().parse(Message.text("assistant", raw))
    assert parsed.tool_calls[0].arguments == {"command": "ls"}


def test_react_returns_message_unchanged_when_no_call():
    msg = Message.text("assistant", "Final Answer: done")
    assert ReActStrategy().parse(msg).tool_calls == []
