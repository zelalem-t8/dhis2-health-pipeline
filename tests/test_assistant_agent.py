"""The answer loop, driven by a scripted fake model: no API key, network or database needed."""

from types import SimpleNamespace

from assistant import agent
from assistant.llm import LLMConfig
from assistant.tools import Tools

CONFIG = LLMConfig("fake", "http://localhost", "key", "fake-model")


def tool_call(name, arguments="{}", call_id="c1"):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
        to_dict=lambda: {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}},
    )


def reply(content=None, calls=None):
    message = SimpleNamespace(content=content, tool_calls=calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class FakeClient:
    """Returns the scripted replies in order and records every request."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        return self.replies.pop(0)


class FakeTools(Tools):
    def __init__(self):
        self.calls = []

    def find_indicator(self, question):
        self.calls.append(question)
        return {"matches": [], "source": "test"}


def run(replies, monkeypatch):
    monkeypatch.setattr(agent, "_context", lambda tools: {
        "today": "2026-12-17", "first_month": "Dec 2024", "last_month": "Nov 2026", "districts": "Bo"})
    client, tools = FakeClient(replies), FakeTools()
    return agent.ask(client, CONFIG, tools, "How many beds?"), client, tools


def test_unknown_tool_and_bad_arguments_come_back_as_errors():
    tools = FakeTools()
    assert "Unknown tool" in tools.call("drop_tables", "{}")["error"]
    assert "Invalid arguments" in tools.call("find_indicator", "{not json")["error"]
    assert "Invalid arguments" in tools.call("find_indicator", '{"wrong": 1}')["error"]


def test_answer_without_tools(monkeypatch):
    answer, _, _ = run([reply(content="No such indicator.")], monkeypatch)
    assert answer.text == "No such indicator." and answer.complete and answer.steps == []


def test_tool_call_is_echoed_back_unchanged(monkeypatch):
    _, client, _ = run([reply(calls=[tool_call("find_indicator", '{"question": "beds"}')]),
                        reply(content="done")], monkeypatch)
    echoed = client.requests[1]["messages"][-2]
    assert echoed["tool_calls"][0]["function"]["arguments"] == '{"question": "beds"}'


def test_searches_are_capped_and_answer_is_forced(monkeypatch):
    search = reply(calls=[tool_call("find_indicator", '{"question": "beds"}')])
    answer, client, tools = run([search] * agent.MAX_STEPS + [reply(content="Not in the database.")], monkeypatch)

    assert len(tools.calls) == agent.MAX_SEARCHES  # later searches never reach the tool
    assert answer.steps[agent.MAX_SEARCHES]["result"] == agent.SEARCH_LIMIT
    assert client.requests[-1]["tool_choice"] == "none"
    assert answer.text == "Not in the database." and not answer.complete


def test_month_bounds_accept_common_formats_and_reject_others():
    import pytest

    from assistant.tools import ToolError, month_bound

    assert month_bound("2025-06") == "2025-06-01"
    assert month_bound("2024-01-01") == "2024-01-01"  # what the model sent in the bug report
    assert month_bound("2024") == "2024-01-01" and month_bound("2024", end=True) == "2024-12-01"
    assert month_bound(None, end=True) == "2999-12-01"
    for bad in ("June 2025", "2025-13", "25-06"):
        with pytest.raises(ToolError):
            month_bound(bad)
