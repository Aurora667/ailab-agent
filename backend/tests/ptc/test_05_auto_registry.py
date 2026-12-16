"""Test automatic PTC discovery without external LLM calls."""

import asyncio

from pydantic import PrivateAttr

from langchain.agents import create_agent
from langchain.tools import tool

from langchain_core.messages import (
    AIMessage,
    ToolMessage,
)

from langchain_core.language_models.fake_chat_models import (
    FakeMessagesListChatModel,
)

from ptc.middleware import build_ptc_stack


# ==================================================
# 1. Mock model
# ==================================================

class ProbeModel(FakeMessagesListChatModel):

    _visible_tools: list = PrivateAttr(
        default_factory=list
    )

    def bind_tools(self, tools, **kwargs):

        self._visible_tools.append([
            tool.name
            if hasattr(tool, "name")
            else str(tool)
            for tool in tools
        ])

        return self


# ==================================================
# 2. New tools without a PTC allowlist
# ==================================================

@tool
def add_numbers(a: int, b: int) -> int:
    """Add two integers."""

    return a + b


@tool
def scale_number(value: int, factor: int) -> int:
    """Multiply an integer by a factor."""

    return value * factor


# ==================================================
# 3. PTC test
# ==================================================

async def main():

    print("=" * 60)
    print("AILab - Automatic PTC Registry Test")
    print("=" * 60)

    code = """
const first = await tools.addNumbers({
    a: 10,
    b: 20
});

const second = await tools.scaleNumber({
    value: Number(first),
    factor: 3
});

console.log("PTC_AUTO_OK=" + second);
"""

    model = ProbeModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "run_code",
                        "args": {
                            "code": code,
                        },
                        "id": "call_auto_ptc_001",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(
                content="PTC completed."
            ),
        ]
    )

    agent = create_agent(

        model=model,

        tools=[
            add_numbers,
            scale_number,
        ],

        middleware=build_ptc_stack(),
    )

    result = await agent.ainvoke({
        "messages": [
            {
                "role": "user",
                "content": "Add and multiply.",
            }
        ]
    })

    # Model must not see the underlying tools.
    assert model._visible_tools

    for names in model._visible_tools:

        assert names == ["run_code"], names

    print("[PASS] Only run_code visible to model")

    # Both new tools must be callable inside QuickJS.
    tool_messages = [
        message
        for message in result["messages"]
        if isinstance(message, ToolMessage)
    ]

    assert len(tool_messages) == 1

    output = str(tool_messages[0].content)

    print("[PTC Output]", output)

    assert "PTC_AUTO_OK=90" in output, output

    print("[PASS] Automatic tool discovery")
    print("[PASS] Sequential PTC execution")
    print("[PASS] Tool result passed to next tool")
    print("[PASS] No manual tool allowlist")

    print("=" * 60)
    print("ALL AUTO PTC TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":

    asyncio.run(main())